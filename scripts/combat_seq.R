# ComBat-seq batch correction of a raw count matrix (sva::ComBat_seq), run before a normalization (2026-12-06).
# Usage: Rscript combat_seq.R counts.tsv design.tsv output.tsv record.json
# design.tsv: sample, batch[, group] in the matrix's column order; group is the biological condition to keep.
suppressPackageStartupMessages({library(sva); library(jsonlite)})
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 4) stop("usage: combat_seq.R counts.tsv design.tsv output.tsv record.json")
counts <- as.matrix(read.delim(args[1], row.names = 1, check.names = FALSE))
design <- read.delim(args[2], colClasses = "character", check.names = FALSE)
if (!identical(design$sample, colnames(counts))) stop("design samples do not match the matrix columns")
group <- if ("group" %in% names(design)) design$group else NULL
adjusted <- ComBat_seq(counts, batch = design$batch, group = group, full_mod = !is.null(group))
dimnames(adjusted) <- dimnames(counts)
if (any(!is.finite(adjusted)) || any(adjusted < 0)) stop("ComBat-seq produced negative or non-finite counts")
write.table(data.frame(gene = rownames(adjusted), adjusted, check.names = FALSE), args[3],
            sep = "\t", quote = FALSE, row.names = FALSE)
batches <- table(design$batch)
write_json(list(
  method = "combat_seq", package = "sva", package_version = as.character(packageVersion("sva")),
  r_version = R.version.string, batches = as.list(setNames(as.integer(batches), names(batches))),
  condition_kept = !is.null(group), full_mod = !is.null(group)
), args[4], auto_unbox = TRUE, pretty = TRUE)
cat(sprintf("ComBat-seq batch correction: %d genes x %d samples, %d batches%s (sva %s).\n", nrow(adjusted),
            ncol(adjusted), length(batches), if (is.null(group)) "" else ", condition kept",
            as.character(packageVersion("sva"))))
