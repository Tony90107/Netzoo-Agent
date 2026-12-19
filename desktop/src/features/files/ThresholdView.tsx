/**
 * The threshold view of a pathway or term table: which rows pass a chosen
 * significance cut-off, and how many would pass at any other.
 *
 * The preview shows a table a page at a time; thresholds need every row, so
 * this view reads the remaining pages itself (bounded) and the manifest
 * beside the file, whose parameters are the run's own thresholds.
 */
import { useEffect, useMemo, useRef, useState } from "react";

import { DaemonConfig } from "../../transport/daemon";
import { Preview, previewFile } from "../../transport/files";
import {
  P_CAP,
  ThresholdRow,
  ThresholdTable,
  Thresholds,
  countPassing,
  curveByEffect,
  curveByP,
  effectMax,
  formatP,
  minusLog10,
  passes,
  readTable,
  runThresholds,
  startingThresholds,
  termLabel,
} from "./thresholds";

/** At most this many preview pages (200 rows each) are read for the view. */
export const MAX_PAGES = 25;
const FDR_CHOICES = [0.001, 0.01, 0.05, 0.1, 0.25];

type Loaded = { table: ThresholdTable | null; partial: boolean; run: Partial<Thresholds> | null };

async function loadAll(config: DaemonConfig, first: Preview): Promise<Loaded> {
  let page = first.offset === 0 ? first : await previewFile(config, first.path, 0, first.version);
  const rows = [...page.rows];
  let pages = 1;
  while (page.next_offset != null && pages < MAX_PAGES) {
    page = await previewFile(config, first.path, page.next_offset, first.version);
    rows.push(...page.rows);
    pages += 1;
  }
  const folder = first.path.includes("/") ? first.path.slice(0, first.path.lastIndexOf("/")) : "";
  const table = readTable(first.columns, rows);
  let run: Partial<Thresholds> | null = null;
  if (table?.kind === "porcupine") {
    try {
      const manifest = await previewFile(config, `${folder}/manifest.json`);
      if (manifest.kind === "text") run = runThresholds(manifest.text, "PORCUPINE");
    } catch {
      run = null;
    }
  }
  return { table, partial: page.next_offset != null, run };
}

/** The width a chart has, so it is drawn to fit rather than scaled. */
function useWidth(fallback = 520) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const node = box.current;
    if (!node) return;
    if (node.clientWidth) setWidth(node.clientWidth);
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => { if (node.clientWidth) setWidth(node.clientWidth); });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return { box, width: Math.max(260, width) };
}

type Tip = { x: number; y: number; title: string; lines: string[] } | null;

function TipBox({ tip, width }: { tip: Tip; width: number }) {
  if (!tip) return null;
  const left = tip.x + 220 > width ? Math.max(0, tip.x - 220) : tip.x + 12;
  return (
    <div className="tv__tip" role="status" style={{ left, top: Math.max(0, tip.y - 56) }}>
      <strong>{tip.title}</strong>
      {tip.lines.map((line) => <div key={line}>{line}</div>)}
    </div>
  );
}

const fmt = (value: number, digits = 2) => (Number.isInteger(value) ? String(value) : value.toFixed(digits));

/** A linear scale: domain [a, b] onto range [c, d]. */
const scale = (a: number, b: number, c: number, d: number) => (v: number) => (b === a ? c : c + ((v - a) / (b - a)) * (d - c));

function ticks(a: number, b: number, count: number): number[] {
  const span = b - a;
  if (span <= 0) return [a];
  const raw = span / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.ceil(a / step) * step; v <= b + 1e-9; v += step) out.push(Number(v.toPrecision(10)));
  return out;
}

function Scatter({ table, t }: { table: ThresholdTable; t: Thresholds }) {
  const { box, width } = useWidth();
  const [tip, setTip] = useState<Tip>(null);
  const H = 280, m = { t: 14, r: 14, b: 40, l: 48 };
  const rows = table.rows.filter((row) => row.signedEffect != null);
  const xs = rows.map((row) => row.signedEffect as number);
  const xLo = Math.min(0, ...xs, table.effectAbsolute ? -t.minEffect : 0) - 0.5, xHi = Math.max(t.minEffect, ...xs) + 0.5;
  const yTop = Math.max(...rows.map((row) => minusLog10(row.p)), -Math.log10(t.fdr));
  const capped = rows.some((row) => minusLog10(row.p) >= P_CAP);
  const yHi = capped ? P_CAP * 1.04 : Math.max(1, yTop * 1.08);
  const x = scale(xLo, xHi, m.l, width - m.r), y = scale(0, yHi, H - m.b, m.t);
  const yTicks = capped ? [0, 50, 100, 150, 200, 250, 300] : ticks(0, yHi, 5);
  const xTicks = ticks(xLo, xHi, Math.max(3, Math.floor(width / 90)));
  const cutX = x(t.minEffect), cutY = y(Math.min(yHi, -Math.log10(t.fdr)));
  return (
    <div className="tv__chart" ref={box}>
      <svg width={width} height={H} role="img"
        aria-label={`Effect size against minus log10 ${table.adjusted ? "adjusted p" : "p"} for each row, with both thresholds drawn`}>
        {yTicks.map((v) => <line key={`g${v}`} className="tv__grid" x1={m.l} x2={width - m.r} y1={y(v)} y2={y(v)} />)}
        <rect className="tv__zone" x={cutX} y={m.t} width={Math.max(0, width - m.r - cutX)} height={Math.max(0, cutY - m.t)} />
        {table.effectAbsolute ? (
          <rect className="tv__zone" x={m.l} y={m.t} width={Math.max(0, x(-t.minEffect) - m.l)} height={Math.max(0, cutY - m.t)} />
        ) : null}
        <line className="tv__axis" x1={m.l} x2={width - m.r} y1={H - m.b} y2={H - m.b} />
        <line className="tv__axis" x1={m.l} x2={m.l} y1={m.t} y2={H - m.b} />
        {xTicks.map((v) => <text key={`x${v}`} x={x(v)} y={H - m.b + 14} textAnchor="middle">{fmt(v, 1)}</text>)}
        {yTicks.map((v) => <text key={`y${v}`} x={m.l - 6} y={y(v) + 4} textAnchor="end">{capped && v === P_CAP ? "≥300" : fmt(v, 1)}</text>)}
        <text x={(m.l + width - m.r) / 2} y={H - 6} textAnchor="middle">{table.effectColumn}{table.kind === "porcupine" ? " (signed: left of 0 is below its random sets)" : ""}</text>
        <text x={12} y={(m.t + H - m.b) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(m.t + H - m.b) / 2})`}>−log10 {table.pColumn}</text>
        <line className="tv__cut" x1={cutX} x2={cutX} y1={m.t} y2={H - m.b} />
        {table.effectAbsolute ? <line className="tv__cut" x1={x(-t.minEffect)} x2={x(-t.minEffect)} y1={m.t} y2={H - m.b} /> : null}
        <line className="tv__cut" x1={m.l} x2={width - m.r} y1={cutY} y2={cutY} />
        <text className="tv__strong" x={cutX + 4} y={H - m.b - 6}>{t.minEffect.toFixed(1)}</text>
        <text className="tv__strong" x={width - m.r - 4} y={cutY - 5} textAnchor="end">{table.pColumn} {t.fdr}</text>
        {rows.map((row, index) => (
          <circle key={`${row.term}-${index}`} className={passes(table, row, t) ? "tv__dot tv__dot--pass" : "tv__dot"}
            cx={x(row.signedEffect as number)} cy={y(minusLog10(row.p))} r={5}
            onMouseEnter={() => setTip({ x: x(row.signedEffect as number), y: y(minusLog10(row.p)), title: termLabel(row.term),
              lines: [`${table.effectColumn} ${fmt(row.signedEffect as number)} · ${table.pColumn} ${formatP(row.p)}`, passes(table, row, t) ? "Passes" : "Does not pass"] })}
            onMouseLeave={() => setTip(null)} />
        ))}
      </svg>
      <TipBox tip={tip} width={width} />
    </div>
  );
}

function Bars({ table, t }: { table: ThresholdTable; t: Thresholds }) {
  const { box, width } = useWidth();
  const [tip, setTip] = useState<Tip>(null);
  const top = [...table.rows].sort((a, b) => a.p - b.p).slice(0, 25);
  const row = 18, m = { t: 8, r: 40, b: 30, l: Math.min(240, Math.max(120, width * 0.4)) };
  const H = m.t + m.b + top.length * row;
  const hi = Math.max(1, ...top.map((r) => minusLog10(r.p)), -Math.log10(t.fdr)) * 1.05;
  const x = scale(0, hi, m.l, width - m.r);
  const cut = x(-Math.log10(t.fdr));
  return (
    <div className="tv__chart" ref={box}>
      <svg width={width} height={H} role="img" aria-label={`The ${top.length} smallest p-values as bars, with the threshold drawn`}>
        {ticks(0, hi, 4).map((v) => (
          <g key={v}>
            <line className="tv__grid" x1={x(v)} x2={x(v)} y1={m.t} y2={H - m.b} />
            <text x={x(v)} y={H - m.b + 14} textAnchor="middle">{fmt(v, 1)}</text>
          </g>
        ))}
        {top.map((r, index) => {
          const label = termLabel(r.term);
          return (
            <g key={`${r.term}-${index}`}
              onMouseEnter={() => setTip({ x: x(minusLog10(r.p)), y: m.t + index * row + 30, title: label, lines: [`${table.pColumn} ${formatP(r.p)}`] })}
              onMouseLeave={() => setTip(null)}>
              <text x={m.l - 6} y={m.t + index * row + 13} textAnchor="end">{label.length > 38 ? `${label.slice(0, 37)}…` : label}</text>
              <rect className={passes(table, r, t) ? "tv__bar tv__bar--pass" : "tv__bar"} x={m.l} y={m.t + index * row + 3}
                width={Math.max(1, x(minusLog10(r.p)) - m.l)} height={row - 6} rx={3} />
            </g>
          );
        })}
        <line className="tv__cut" x1={cut} x2={cut} y1={m.t} y2={H - m.b} />
        <text className="tv__strong" x={cut + 4} y={H - m.b - 4}>{t.fdr}</text>
        <text x={(m.l + width - m.r) / 2} y={H - 4} textAnchor="middle">−log10 {table.pColumn}</text>
      </svg>
      <TipBox tip={tip} width={width} />
    </div>
  );
}

function Curve({ points, current, log, xLabel, unit }: {
  points: { at: number; count: number }[]; current: number; log: boolean; xLabel: string; unit: string;
}) {
  const { box, width } = useWidth(360);
  const [tip, setTip] = useState<Tip>(null);
  const H = 200, m = { t: 22, r: 14, b: 40, l: 40 };
  const f = (v: number) => (log ? Math.log10(v) : v);
  const lo = f(points[0].at), hi = f(points[points.length - 1].at);
  const top = Math.max(1, ...points.map((p) => p.count));
  const x = scale(lo, hi, m.l, width - m.r), y = scale(0, top * 1.1, H - m.b, m.t);
  let path = "";
  points.forEach((p, i) => {
    const px = x(f(p.at)), py = y(p.count);
    path += i === 0 ? `M${px},${py}` : `H${px}V${py}`;
  });
  const nearest = points.reduce((a, b) => (Math.abs(f(b.at) - f(current)) < Math.abs(f(a.at) - f(current)) ? b : a));
  const cx = x(Math.min(hi, Math.max(lo, f(current))));
  const xTicks = log ? [-6, -5, -4, -3, -2, -1, 0] : ticks(lo, hi, Math.max(3, Math.floor(width / 80)));
  return (
    <div className="tv__chart tv__chart--small" ref={box}>
      <svg width={width} height={H} role="img" aria-label={`How many rows pass as the ${xLabel} moves`}
        onMouseMove={(event) => {
          const bounds = event.currentTarget.getBoundingClientRect();
          const px = event.clientX - bounds.left;
          const value = lo + ((px - m.l) / (width - m.l - m.r)) * (hi - lo);
          const hit = points.reduce((a, b) => (Math.abs(f(b.at) - value) < Math.abs(f(a.at) - value) ? b : a));
          setTip({ x: x(f(hit.at)), y: y(hit.count), title: `${unit} ${log ? formatP(hit.at) : fmt(hit.at)}`, lines: [`${hit.count} pass`] });
        }}
        onMouseLeave={() => setTip(null)}>
        {ticks(0, top * 1.1, 4).map((v) => <line key={`g${v}`} className="tv__grid" x1={m.l} x2={width - m.r} y1={y(v)} y2={y(v)} />)}
        {ticks(0, top * 1.1, 4).filter(Number.isInteger).map((v) => <text key={`y${v}`} x={m.l - 6} y={y(v) + 4} textAnchor="end">{v}</text>)}
        <line className="tv__axis" x1={m.l} x2={width - m.r} y1={H - m.b} y2={H - m.b} />
        {xTicks.map((v) => <text key={`x${v}`} x={x(v)} y={H - m.b + 14} textAnchor="middle">{log ? (v === 0 ? "1" : `1e${v}`) : fmt(v, 1)}</text>)}
        <text x={(m.l + width - m.r) / 2} y={H - 6} textAnchor="middle">{xLabel}</text>
        <path className="tv__line" d={path} />
        <line className="tv__cut" x1={cx} x2={cx} y1={m.t} y2={H - m.b} />
        <circle className="tv__dot tv__dot--pass" cx={cx} cy={y(nearest.count)} r={4} />
        <text className="tv__strong" x={cx < width * 0.6 ? cx + 6 : cx - 6} y={m.t - 6} textAnchor={cx < width * 0.6 ? "start" : "end"}>{nearest.count} pass</text>
      </svg>
      <TipBox tip={tip} width={width} />
    </div>
  );
}

function sortRows(table: ThresholdTable, t: Thresholds): ThresholdRow[] {
  return [...table.rows].sort((a, b) => Number(passes(table, b, t)) - Number(passes(table, a, t))
    || a.p - b.p || (b.signedEffect ?? 0) - (a.signedEffect ?? 0));
}

export function ThresholdBody({ table, run, partial }: { table: ThresholdTable; run: Partial<Thresholds> | null; partial: boolean }) {
  const start = useMemo(() => startingThresholds(table, run), [table, run]);
  const [t, setT] = useState<Thresholds>(start);
  useEffect(() => setT(start), [start]);
  const passing = countPassing(table, t);
  const unit = table.kind === "porcupine" ? "pathways" : "terms";
  const fdrChoices = [...new Set([...FDR_CHOICES, start.fdr])].sort((a, b) => a - b);
  const top = effectMax(table);
  const atRun = t.fdr === start.fdr && t.minEffect === start.minEffect && t.minCount === start.minCount;
  const agreed = table.verdictColumn && atRun && run
    ? table.rows.filter((row) => row.verdict != null && row.verdict !== passes(table, row, t)).length : null;
  const maxCount = Math.max(1, ...table.rows.map((row) => row.count ?? 0));
  return (
    <div className="tv">
      <p className="tv__lead">
        <strong>{passing}</strong> of {table.rows.length} {unit} pass: {table.pColumn} below <strong>{t.fdr}</strong>
        {table.effectColumn ? <>, {table.effectAbsolute ? `|${table.effectColumn}|` : table.effectColumn} above <strong>{t.minEffect.toFixed(1)}</strong></> : null}
        {table.countColumn && t.minCount > 0 ? <>, {table.countColumn} at least <strong>{t.minCount}</strong></> : null}.
      </p>
      {run ? (
        <p className="tv__note">
          This run's own thresholds (manifest.json): {run.fdr != null ? `FDR ${run.fdr}` : ""}{run.fdr != null && run.minEffect != null ? ", " : ""}{run.minEffect != null ? `effect size ${run.minEffect}` : ""}.
          {agreed === 0 ? " At these values the view marks the same rows as the run's significant column." : null}
          {agreed ? ` At these values ${agreed} row${agreed === 1 ? "" : "s"} differ from the run's significant column.` : null}
        </p>
      ) : null}
      {!table.adjusted ? <p className="tv__note tv__warn">This table has no adjusted p-value column, so the threshold applies to raw p-values ({table.pColumn}).</p> : null}
      {partial ? <p className="tv__note tv__warn">Only the first {table.rows.length + table.unreadable} rows were read; open the file elsewhere to see the rest.</p> : null}
      {table.unreadable ? <p className="tv__note">{table.unreadable} row{table.unreadable === 1 ? "" : "s"} without a readable p-value left out.</p> : null}
      {table.kind === "porcupine" ? (
        <p className="tv__note">PORCUPINE's p-values come from a test against its random gene sets, so most pathways above their random sets get a p-value near 0; the effect-size threshold does most of the filtering.</p>
      ) : null}

      <div className="tv__controls" role="group" aria-label="Thresholds">
        <label>{table.adjusted ? "Adjusted p below" : "p below"}
          <select aria-label="p-value threshold" value={String(t.fdr)} onChange={(event) => setT({ ...t, fdr: Number(event.target.value) })}>
            {fdrChoices.map((value) => <option key={value} value={String(value)}>{value}</option>)}
          </select>
        </label>
        {table.effectColumn ? (
          <label>{table.effectAbsolute ? `|${table.effectColumn}|` : table.effectColumn} above
            <span className="tv__range">
              <input type="range" aria-label="Effect size threshold" min={0} max={top} step={top > 20 ? 0.5 : 0.1} value={t.minEffect}
                onChange={(event) => setT({ ...t, minEffect: Number(event.target.value) })} />
              <output>{t.minEffect.toFixed(1)}</output>
            </span>
          </label>
        ) : null}
        {table.countColumn ? (
          <label>{table.countColumn} at least
            <span className="tv__range">
              <input type="range" aria-label="Minimum gene count" min={0} max={maxCount} step={1} value={t.minCount}
                onChange={(event) => setT({ ...t, minCount: Number(event.target.value) })} />
              <output>{t.minCount}</output>
            </span>
          </label>
        ) : null}
        <button type="button" className="btn btn--quiet btn--small" disabled={atRun} onClick={() => setT(start)}>
          {run ? "Back to the run's thresholds" : "Back to the defaults"}
        </button>
      </div>

      <section className="tv__card">
        <h3>{table.effectColumn ? "Effect size against significance" : `The ${Math.min(25, table.rows.length)} smallest p-values`}</h3>
        <div className="tv__legend"><span><i className="tv__sw tv__sw--pass" />Passes</span><span><i className="tv__sw" />Does not pass</span></div>
        {table.effectColumn ? <Scatter table={table} t={t} /> : <Bars table={table} t={t} />}
      </section>

      <div className="tv__pair">
        <section className="tv__card">
          <h3>How many pass as the p threshold moves</h3>
          <Curve points={curveByP(table, t)} current={t.fdr} log xLabel={`${table.pColumn} below`} unit="p below" />
        </section>
        {table.effectColumn ? (
          <section className="tv__card">
            <h3>How many pass as the effect-size threshold moves</h3>
            <Curve points={curveByEffect(table, t)} current={t.minEffect} log={false} xLabel={`${table.effectColumn} above`} unit="effect above" />
          </section>
        ) : null}
      </div>

      <section className="tv__card">
        <h3>Every row, passing first</h3>
        <table className="fv__table tv__table">
          <thead>
            <tr>
              <th>{table.termColumn}</th>
              <th>{table.pColumn}</th>
              {table.effectColumn ? <th>{table.effectColumn}{table.kind === "porcupine" ? " (signed)" : ""}</th> : null}
              {table.countColumn ? <th>{table.countColumn}</th> : null}
              <th>Passes</th>
            </tr>
          </thead>
          <tbody>
            {sortRows(table, t).map((row, index) => {
              const ok = passes(table, row, t);
              return (
                <tr key={`${row.term}-${index}`} className={ok ? "tv__row--pass" : undefined}>
                  <td title={row.term}>{termLabel(row.term)}</td>
                  <td>{formatP(row.p)}</td>
                  {table.effectColumn ? <td>{row.signedEffect == null ? "" : fmt(row.signedEffect)}</td> : null}
                  {table.countColumn ? <td>{row.count ?? ""}</td> : null}
                  <td className={ok ? "tv__yes" : "tv__no"}>{ok ? "✓ yes" : "no"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
}

export function ThresholdView({ config, preview }: { config: DaemonConfig; preview: Preview }) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null); setError(null);
    loadAll(config, preview).then((result) => { if (live) setLoaded(result); })
      .catch((problem) => { if (live) setError(problem instanceof Error ? problem.message : String(problem)); });
    return () => { live = false; };
  }, [config, preview.path, preview.version]);
  if (error) return <div className="fv__error" role="alert">{error}</div>;
  if (!loaded) return <div className="fv__loading" role="status">Reading every row…</div>;
  if (!loaded.table || loaded.table.rows.length === 0) return <div className="fv__none">No row has a readable p-value.</div>;
  return <ThresholdBody table={loaded.table} run={loaded.run} partial={loaded.partial} />;
}
