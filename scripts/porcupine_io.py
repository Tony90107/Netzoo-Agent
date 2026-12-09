"""Read and validate the PORCUPINE input contract (no side effects).

PORCUPINE analyses a population of sample-specific regulator->target networks.
The accepted layout is the labelled edge table that netZooPy writes for
LIONESS-PANDA (``tf gene <sample ...>``) and that the harness writes for
LIONESS-PUMA (``regulator gene prior_weight <sample ...>``):

* rows are edges, one unique (regulator, target) pair per row;
* the first two columns are the regulator (TF) and target gene identifiers;
* an optional third prior column (``prior``/``prior_weight``/``motif``) is an
  edge annotation, never a sample;
* every remaining column is one sample; sample IDs must be unique and every
  value finite and numeric.

Gene-gene co-expression tables (``gene1 gene2 ...``) and headerless or NumPy
LIONESS exports are rejected because they lack TF->gene edge labels.

The values must be edge weights, one per edge in each sample (2026-12-06). Refused, each with its own reason:
graph files (networkx/igraph GraphML, GML, GEXF, pickles, headerless edge lists), which are not the table;
an edge list with no weight column or a single one (one network, not one per sample); per-node tables
(one gene or regulator per row, such as an indegree or outdegree matrix); columns named as network summary
statistics (indegree, outdegree, betweenness, ...); 0/1 values only (edge presence, no weight); and per-node
summaries copied onto edges (every edge of a regulator, or of a target, has the same value in every sample).
The pathway file is a GMT: pathway name, description, gene IDs (tab separated).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

REGULATOR_NAMES = frozenset({"tf", "regulator", "reg", "source", "tf_id"})
TARGET_NAMES = frozenset({"gene", "target", "tar", "target_gene"})
PRIOR_NAMES = frozenset({"prior", "prior_weight", "motif"})
COEXPRESSION_NAMES = frozenset({"gene1", "gene2"})
#: First columns that name one node per row (with a number in the second column: a per-node table).
NODE_NAMES = REGULATOR_NAMES | TARGET_NAMES | frozenset({"node", "name", "id", "gene_id", "symbol", "gene_symbol"})
#: Column names of network summary statistics: a value per node (or a whole-network score), never an edge weight
#: in one sample.
SUMMARY_COLUMN = re.compile(
    r"^(?:(?:in|out|total|weighted|w)?[_\- ]?(?:degree|strength)(?:[_\- ]?centrality)?"
    r"|(?:betweenness|closeness|eigenvector|page[_\- ]?rank|katz|harmonic|hubs?|authority|coreness|clustering"
    r"|transitivity)(?:[_\- ]?(?:centrality|score|coefficient))?"
    r"|centrality|targeting[_\- ]?scores?)$",
    re.IGNORECASE,
)
#: Graph files written by networkx or igraph (Python or R). Pickles and R data files are never opened: loading one
#: runs code from the file.
GRAPH_SUFFIXES = {
    ".graphml": "GraphML", ".gml": "GML", ".gexf": "GEXF", ".net": "Pajek", ".pajek": "Pajek",
    ".gpickle": "pickled graph", ".pickle": "pickled graph", ".pkl": "pickled graph",
    ".rds": "R data", ".rda": "R data", ".rdata": "R data",
    ".edgelist": "edge list", ".edges": "edge list", ".ncol": "edge list", ".lgl": "edge list",
    ".adjlist": "adjacency list", ".dot": "DOT", ".gv": "DOT",
}
#: GraphML/GML/GEXF files up to this size are opened with networkx to report their edge attributes.
GRAPH_READ_LIMIT = 50 * 1024 * 1024
MIN_SAMPLES = 8
#: irlba::prcomp_irlba computes 3 components and stops below 4 edges; every target gene kept for R has at least
#: one usable edge, so 4 genes guarantee 4 edges for a pathway and for every random gene set of that size.
MIN_PATHWAY_GENES = 4
DEFAULTS = {
    "min_pathway_size": 5,
    "max_pathway_size": 150,
    "n_permutations": 1000,
    "n_cores": 1,
    "scale_data": True,
    "center_data": True,
    "fdr_threshold": 0.05,
    "min_effect_size": 2.0,
    "seed": 1,
}

__all__ = [
    "DEFAULTS",
    "MIN_SAMPLES",
    "PorcupineNetwork",
    "parameter_errors",
    "read_gmt",
    "read_sample_network",
    "scan_sample_network",
    "write_r_matrix",
]


@dataclass
class PorcupineNetwork:
    regulators: pd.Series
    targets: pd.Series
    values: pd.DataFrame  # edges x samples, numeric; empty when only scanned
    prior_column: str | None = None
    errors: list[str] = field(default_factory=list)
    sample_names: list[str] = field(default_factory=list)
    constant_edges: int = 0  # edges whose weight is identical in every sample

    @property
    def n_edges(self) -> int:
        return int(self.targets.shape[0])

    @property
    def samples(self) -> list[str]:
        return list(self.sample_names)


#: Rows parsed at a time when the matrix is only checked, so memory stays at one chunk
#: plus the edge labels however large the network (a genome-scale LIONESS table is
#: ~11M edges x samples).
SCAN_CHUNK_ROWS = 200_000


def _separator(path: Path) -> str:
    suffix = path.suffix.casefold()
    if suffix == ".csv":
        return ","
    if suffix == ".tsv":
        return "\t"
    with path.open("r", encoding="utf-8") as handle:
        first = handle.readline()
    return "\t" if "\t" in first else r"\s+"


_TABLE_SHAPE = (
    "PORCUPINE reads one labelled text table: tf (regulator), gene (target), then one edge-weight column per "
    "sample, one row per regulator->target edge (LIONESS-PANDA, LIONESS-PUMA or SCORPION output)"
)


def _is_number(text: str) -> bool:
    try:
        return bool(np.isfinite(float(text)))
    except ValueError:
        return False


def _graph_edge_attributes(resolved: Path, kind: str) -> str:
    """What the graph's edges carry, read with networkx when the file is small enough; "" when unknown."""
    if kind not in {"GraphML", "GML", "GEXF"} or resolved.stat().st_size > GRAPH_READ_LIMIT:
        return ""
    try:
        import networkx as nx

        reader = {"GraphML": nx.read_graphml, "GML": nx.read_gml, "GEXF": nx.read_gexf}[kind]
        graph = reader(resolved)
    except Exception:  # noqa: BLE001 - an unreadable graph only loses the detail, never the refusal
        return ""
    numeric: dict[str, int] = {}
    for _, _, attributes in graph.edges(data=True):
        for name, value in attributes.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool) and name not in {"id", "label"}:
                numeric[name] = numeric.get(name, 0) + 1
    names = sorted(name for name, count in numeric.items() if count == graph.number_of_edges())
    edges = graph.number_of_edges()
    if not edges:
        return "; the graph has no edges"
    if not names:
        return f"; its {edges} edges carry no numeric attribute, so it has no edge weights"
    stats = [name for name in names if SUMMARY_COLUMN.match(name)]
    if stats:
        return (f"; its edges carry {', '.join(stats[:4])}, which are network summary statistics, not "
                "per-sample edge weights")
    if len(names) == 1:
        return f"; its {edges} edges carry one weight ('{names[0]}'), so it is one network, not one per sample"
    return (f"; its {edges} edges carry {len(names)} numeric attributes ({', '.join(names[:4])}"
            f"{', ...' if len(names) > 4 else ''}); if each is one sample's weight, export them as that table")


def _graph_file_error(resolved: Path, first_line: str) -> str | None:
    """A networkx/igraph graph file, named by its suffix or its first line; None for a delimited table."""
    kind = GRAPH_SUFFIXES.get(resolved.suffix.casefold())
    head = first_line.lstrip("\ufeff").strip()
    if kind is None and (head.startswith("<?xml") or head.startswith("<graphml") or head.startswith("<gexf")):
        kind = "GEXF" if "gexf" in head else "GraphML"
    elif kind is None and re.match(r"^(?:di)?graph\s*\[", head):
        kind = "GML"
    elif kind is None and re.match(r"^\*vertices\b", head, re.IGNORECASE):
        kind = "Pajek"
    if kind is None:
        return None
    if kind in {"pickled graph", "R data"}:
        return (f"sample_network_file is a {kind} file (networkx or igraph object); it is not opened, because "
                f"loading it would run code from the file. {_TABLE_SHAPE}.")
    detail = _graph_edge_attributes(resolved, kind)
    if kind == "edge list" and sum(_is_number(name) for name in re.split(r"[\s,]+", head)[2:]) <= 2:
        detail = "; with at most two numbers per edge it holds one network, not one per sample"
    article = "an" if kind[0] in "AEIOUaeiou" else "a"
    return f"sample_network_file is {article} {kind} graph file (networkx or igraph export){detail}. {_TABLE_SHAPE}."


def _header_error(resolved: Path, separator: str, columns: list[str], lowered: list[str]) -> str:
    """The reason a header is not ``tf gene <samples>``: a weightless edge list, a per-node table, or no header."""
    if len(columns) == 2 and lowered[0] in REGULATOR_NAMES and lowered[1] in TARGET_NAMES:
        return ("sample_network_file has regulator and target columns but no edge-weight column (an edge list "
                f"without weights, such as a networkx or igraph graph with no weight attribute). {_TABLE_SHAPE}.")
    if len(columns) >= 2 and _is_number(columns[min(2, len(columns) - 1)]):
        numbers = sum(_is_number(name) for name in columns[2:])
        what = (" With at most two numbers per edge, it is one network (such as an aggregate PANDA network or a "
                "networkx/igraph edge list), not one per sample." if numbers <= 2 else
                " If its columns are samples, add a header row: tf, gene, then the sample IDs in column order.")
        return ("sample_network_file has no header row: its first line is data ("
                + ", ".join(columns[:3]) + f"). {_TABLE_SHAPE}.{what}")
    if len(columns) >= 2 and lowered[0] in NODE_NAMES and lowered[1] not in REGULATOR_NAMES | TARGET_NAMES:
        try:
            with resolved.open("r", encoding="utf-8") as handle:
                handle.readline()
                row = handle.readline().rstrip("\r\n")
        except (OSError, UnicodeDecodeError):
            row = ""
        fields = re.split(r"[\s,]+", row.strip())
        if len(fields) >= 2 and _is_number(fields[1].strip()):
            return (f"sample_network_file has one identifier per row ('{columns[0]}' then numbers), so each row is "
                    "a single gene or regulator, not a regulator->target edge: a per-node summary such as indegree, "
                    f"outdegree or targeting scores per sample, not edge weights. {_TABLE_SHAPE}.")
    return (
        "sample_network_file header must start with a regulator column (tf/regulator) and a target "
        "column (gene/target), followed by one column per sample; got: " + ", ".join(columns[:4])
    )


def _layout(resolved: Path, empty: PorcupineNetwork) -> tuple[str, list[str], str | None, list[str]] | None:
    """Separator, header names, prior column and sample columns -- or None with the error in `empty`."""
    if not resolved.is_file():
        empty.errors.append(f"sample_network_file must be an existing regular file: {resolved}")
        return None
    if resolved.suffix.casefold() in {".npy", ".npz", ".mat", ".h5"}:
        empty.errors.append(
            "sample_network_file must be a labelled text table (tf, gene, sample columns); "
            "binary LIONESS exports carry no regulator/target labels. Re-export LIONESS as .txt/.tsv/.csv."
        )
        return None
    if GRAPH_SUFFIXES.get(resolved.suffix.casefold()) in {"pickled graph", "R data"}:
        empty.errors.append(_graph_file_error(resolved, ""))
        return None
    try:
        separator = _separator(resolved)
        # The names come from the raw line: pandas would rename a repeated header ("S1", "S1" -> "S1.1").
        with resolved.open("r", encoding="utf-8") as handle:
            raw_header = handle.readline().rstrip("\r\n")
    except (OSError, UnicodeDecodeError) as error:
        empty.errors.append(f"sample_network_file could not be read: {error}")
        return None
    # LIONESS-PUMA .tsv/.csv files headed by the harness before 2026-11-05 have a space-separated header.
    space_header = separator == r"\s+" or (separator not in raw_header and len(raw_header.split()) >= 3)
    columns = [name.strip() for name in (
        re.split(r"\s+", raw_header.strip()) if space_header else raw_header.split(separator)
    )]
    lowered = [name.casefold() for name in columns]
    if lowered[:2] and set(lowered[:2]) == COEXPRESSION_NAMES:
        empty.errors.append(
            "sample_network_file is a gene-gene co-expression network (gene1, gene2); "
            "PORCUPINE needs regulator->target (TF->gene) edges such as LIONESS-PANDA or LIONESS-PUMA output"
        )
        return None
    if len(columns) < 3 or lowered[0] not in REGULATOR_NAMES or lowered[1] not in TARGET_NAMES:
        # A graph file is named only when the header is not the table's: a tf/gene table saved as .net still reads.
        empty.errors.append(_graph_file_error(resolved, raw_header) or _header_error(resolved, separator, columns, lowered))
        return None
    prior = columns[2] if lowered[2] in PRIOR_NAMES else None
    samples = columns[3:] if prior else columns[2:]
    stats = [name for name in samples if SUMMARY_COLUMN.match(name)]
    if stats:
        empty.errors.append(
            f"sample_network_file columns {', '.join(stats[:4])} are network summary statistics, not edge weights "
            f"in one sample each. {_TABLE_SHAPE}."
        )
        return None
    if len(samples) == 1:
        empty.errors.append(
            f"sample_network_file has a single value column ('{samples[0]}'), so it holds one network (an "
            "aggregate network, or a networkx or igraph edge list with one weight), not one network per sample. "
            f"{_TABLE_SHAPE}; at least {MIN_SAMPLES} samples."
        )
        return None
    return separator, columns, prior, samples


def _chunks(resolved: Path, separator: str, columns: list[str], *, nrows: int | None, chunksize: int | None):
    """The table parsed with the C engine: labels as text, everything else as float64 (positional names)."""
    names = [f"c{index}" for index in range(len(columns))]
    dtype = {name: (str if index < 2 else "float64") for index, name in enumerate(names)}
    return pd.read_csv(
        resolved, sep=separator, engine="c", header=0, names=names, dtype=dtype, nrows=nrows,
        chunksize=chunksize, keep_default_na=True, na_filter=True,
    )


def _check_labels_and_samples(network: PorcupineNetwork, sample_columns: list[str]) -> None:
    errors = network.errors
    if any(not name or name.startswith("Unnamed:") for name in sample_columns):
        errors.append("sample_network_file sample column names must be non-empty")
    if len(set(sample_columns)) != len(sample_columns):
        errors.append("sample_network_file sample IDs (column names) must be unique")
    if network.targets.empty:
        errors.append("sample_network_file contains no edge rows")
        return
    if (network.regulators == "").any() or (network.targets == "").any():
        errors.append("sample_network_file regulator and target identifiers must be non-empty")
    if pd.MultiIndex.from_arrays([network.regulators, network.targets]).duplicated().any():
        errors.append("sample_network_file must have one row per unique regulator->target edge")


_NON_NUMERIC = "sample_network_file edge weights must all be finite numeric values"
_BINARY = (
    "sample_network_file holds only 0 and 1, so it records which edges are present, not edge weights; PORCUPINE "
    "analyses the edge weights of sample-specific networks (such as LIONESS-PANDA output)"
)


def _copied_node_values(labels: np.ndarray, values: np.ndarray) -> bool:
    """Every edge sharing a label (regulator or target) has the same value in every sample, and edges vary.

    That is a per-node summary (outdegree, indegree, targeting score) copied onto the node's edges: real edge
    weights of one regulator differ between its targets. Needs at least two labels with two or more edges.
    """
    if values.shape[0] < 4 or not values.size or np.nanmax(values) == np.nanmin(values):
        return False
    order = np.argsort(labels, kind="stable")
    ordered_labels, ordered = labels[order], values[order]
    same_node = ordered_labels[1:] == ordered_labels[:-1]
    groups = np.unique(ordered_labels[1:][same_node])
    if groups.size < 2:
        return False
    return bool((ordered[1:][same_node] == ordered[:-1][same_node]).all())


def _copied_summary_error(regulators: np.ndarray, targets: np.ndarray, values: np.ndarray) -> str | None:
    for labels, node, summary in ((regulators, "regulator", "outdegree"), (targets, "target gene", "indegree")):
        if _copied_node_values(labels, values):
            return (
                f"sample_network_file gives every edge of a {node} the same value in each sample, so the values "
                f"are a per-{node.split()[0]} summary (such as {summary} or a targeting score) copied onto the "
                "edges, not edge weights; PORCUPINE needs each edge's own weight in each sample"
            )
    return None


def _read(path: str | Path, *, nrows: int | None, keep_values: bool) -> PorcupineNetwork:
    resolved = Path(path)
    empty = PorcupineNetwork(pd.Series(dtype=str), pd.Series(dtype=str), pd.DataFrame())
    layout = _layout(resolved, empty)
    if layout is None:
        return empty
    separator, columns, prior, sample_columns = layout
    network = PorcupineNetwork(pd.Series(dtype=str), pd.Series(dtype=str), pd.DataFrame(),
                               prior_column=prior, sample_names=sample_columns)
    if not sample_columns:
        network.errors.append("sample_network_file has no sample columns")
        return network
    first_sample = len(columns) - len(sample_columns)
    regulators, targets, blocks = [], [], []
    finite, constant, binary, copied = True, 0, True, None
    try:
        reader = _chunks(resolved, separator, columns, nrows=nrows, chunksize=None if keep_values else SCAN_CHUNK_ROWS)
        for chunk in ([reader] if keep_values else reader):
            regulators.append(chunk.iloc[:, 0].astype(str).str.strip())
            targets.append(chunk.iloc[:, 1].astype(str).str.strip())
            block = chunk.iloc[:, first_sample:]
            values = block.to_numpy(dtype=float)
            finite = finite and bool(np.isfinite(values).all())
            binary = binary and bool(np.isin(values, (0.0, 1.0)).all())
            if not blocks and not regulators[1:] and finite:  # the first chunk is enough to see copied values
                copied = _copied_summary_error(regulators[0].to_numpy(dtype=str), targets[0].to_numpy(dtype=str), values)
            if values.size:
                constant += int((np.nanmax(values, axis=1) == np.nanmin(values, axis=1)).sum()) if finite else 0
            if keep_values:
                blocks.append(block)
    except ValueError as error:
        # The C parser refuses a non-numeric weight, and a row with the wrong number of fields.
        network.errors.append(
            _NON_NUMERIC if "could not convert" in str(error) or "Unable to parse" in str(error)
            else f"sample_network_file could not be parsed as a delimited table: {error}"
        )
        return network
    except (OSError, pd.errors.ParserError) as error:
        network.errors.append(f"sample_network_file could not be parsed as a delimited table: {error}")
        return network
    network.regulators = pd.concat(regulators, ignore_index=True) if regulators else pd.Series(dtype=str)
    network.targets = pd.concat(targets, ignore_index=True) if targets else pd.Series(dtype=str)
    network.constant_edges = constant
    if keep_values and blocks:
        values = pd.concat(blocks, ignore_index=True)
        values.columns = sample_columns
        network.values = values
    _check_labels_and_samples(network, sample_columns)
    if not finite:
        network.errors.append(_NON_NUMERIC)
    elif network.n_edges and binary:
        network.errors.append(_BINARY)
    elif copied:
        network.errors.append(copied)
    return network


def read_sample_network(path: str | Path, *, nrows: int | None = None) -> PorcupineNetwork:
    """Parse a labelled edges-by-samples network table with its values; errors are collected, not raised."""
    return _read(path, nrows=nrows, keep_values=True)


def scan_sample_network(path: str | Path) -> PorcupineNetwork:
    """Check the whole table chunk by chunk, keeping only the edge labels (``values`` stays empty).

    The input checks need the labels, the sample names, whether every weight is finite and how many edges are
    constant -- not the matrix itself, which only the runner loads.
    """
    return _read(path, nrows=None, keep_values=False)


def write_r_matrix(path: str | Path, out_path: str | Path, *, drop_constant: bool) -> tuple[int, int, set[str]]:
    """Stream the checked network into the ``regulator, target, <samples>`` TSV PORCUPINE's R script reads.

    Chunk by chunk, so the matrix is never held in Python. With ``drop_constant`` (scale_data), an edge whose
    weight is identical in every sample is left out: it cannot be scaled to unit variance and would abort the
    PCA. Returns (edges written, edges dropped, target genes written). Call it on a table that passed
    ``scan_sample_network``.
    """
    resolved = Path(path)
    layout = _layout(resolved, PorcupineNetwork(pd.Series(dtype=str), pd.Series(dtype=str), pd.DataFrame()))
    if layout is None:
        raise ValueError("sample_network_file failed its input check")
    separator, columns, _, sample_columns = layout
    first_sample = len(columns) - len(sample_columns)
    written = dropped = 0
    targets: set[str] = set()
    with Path(out_path).open("w", encoding="utf-8", newline="") as handle:
        handle.write("\t".join(["regulator", "target", *sample_columns]) + "\n")
        for chunk in _chunks(resolved, separator, columns, nrows=None, chunksize=SCAN_CHUNK_ROWS):
            values = chunk.iloc[:, first_sample:]
            keep = (values.max(axis=1) != values.min(axis=1)) if drop_constant else pd.Series(True, index=chunk.index)
            out = values[keep].copy()
            out.insert(0, "target", chunk.iloc[:, 1].astype(str).str.strip()[keep].to_numpy())
            out.insert(0, "regulator", chunk.iloc[:, 0].astype(str).str.strip()[keep].to_numpy())
            out.to_csv(handle, sep="\t", header=False, index=False, float_format="%.10g")
            written += int(keep.sum())
            dropped += int((~keep).sum())
            targets.update(out["target"])
    return written, dropped, targets


def read_gmt(path: str | Path) -> tuple[dict[str, list[str]], list[str]]:
    resolved = Path(path)
    if not resolved.is_file():
        return {}, [f"pathway_file must be an existing regular file: {resolved}"]
    try:
        lines = resolved.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        return {}, [f"pathway_file could not be read: {error}"]
    pathways: dict[str, list[str]] = {}
    errors: list[str] = []
    for number, raw in enumerate(lines, 1):
        if not raw.strip():
            continue
        fields = [value.strip() for value in raw.split("\t")]
        genes = [gene for gene in fields[2:] if gene]
        if len(fields) < 3 or not fields[0] or not genes:
            errors.append(f"pathway_file line {number} must be GMT: pathway name, description, and at least one gene (tab separated)")
            continue
        if fields[0] in pathways:
            errors.append(f"pathway_file pathway names must be unique: {fields[0]}")
            continue
        pathways[fields[0]] = list(dict.fromkeys(genes))
    if not pathways and not errors:
        errors.append("pathway_file contains no GMT pathways")
    return pathways, errors


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def parameter_errors(params: dict) -> list[str]:
    get = lambda name: params.get(name, DEFAULTS[name])  # noqa: E731
    errors: list[str] = []
    low, high = get("min_pathway_size"), get("max_pathway_size")
    if not _is_int(low) or low < MIN_PATHWAY_GENES:
        errors.append(
            f"min_pathway_size must be an integer of at least {MIN_PATHWAY_GENES}: PORCUPINE's PCA (irlba, 3 components) "
            "needs at least 4 edges, and a pathway or random gene set of 4 genes is sure to have them"
        )
    if not _is_int(high) or high < MIN_PATHWAY_GENES:
        errors.append(f"max_pathway_size must be an integer of at least {MIN_PATHWAY_GENES}")
    if not errors and high < low:
        errors.append("max_pathway_size must be greater than or equal to min_pathway_size")
    if not _is_int(get("n_permutations")) or get("n_permutations") < 2:
        errors.append("n_permutations must be an integer of at least 2 (the t-test needs a random null)")
    if not _is_int(get("n_cores")) or get("n_cores") < 1:
        errors.append("n_cores must be a positive integer")
    if not _is_int(get("seed")):
        errors.append("seed must be an integer")
    for name in ("scale_data", "center_data"):
        if not isinstance(get(name), bool):
            errors.append(f"{name} must be true or false")
    fdr = get("fdr_threshold")
    if isinstance(fdr, bool) or not isinstance(fdr, (int, float)) or not 0 < fdr <= 1:
        errors.append("fdr_threshold must be a number in (0, 1]")
    es = get("min_effect_size")
    if isinstance(es, bool) or not isinstance(es, (int, float)) or es < 0:
        errors.append("min_effect_size must be a non-negative number")
    return errors
