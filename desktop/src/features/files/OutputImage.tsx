/**
 * An image a run wrote, loaded through the daemon. Used for the thumbnails in
 * the conversation and saved sessions, and the full view in Outputs.
 */
import { useEffect, useState } from "react";

import { DaemonConfig } from "../../transport/daemon";
import { fetchImage, isImagePath } from "../../transport/files";

export function OutputImage({ config, path, className }: { config: DaemonConfig; path: string; className?: string }) {
  const [source, setSource] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    setSource(null); setError(null);
    fetchImage(config, path, controller.signal).then(setSource).catch((problem) => {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : String(problem));
    });
    return () => controller.abort();
  }, [config, path]);
  const name = path.split("/").pop() ?? path;
  if (error) return <div className={`oimg oimg--error ${className ?? ""}`} title={error}>Could not load {name}</div>;
  if (!source) return <div className={`oimg oimg--loading ${className ?? ""}`} aria-label={`Loading ${name}`} />;
  return <img className={`oimg ${className ?? ""}`} src={source} alt={name} />;
}

/** A row of clickable thumbnails; each opens the file in Outputs. */
export function FigureStrip({ config, paths, onOpen, label = "Figures" }: {
  config: DaemonConfig; paths: string[]; onOpen?: (path: string) => void; label?: string;
}) {
  const images = [...new Set(paths.filter(isImagePath))].slice(0, 6);
  if (images.length === 0) return null;
  return (
    <figure className="figures" aria-label={label}>
      <div className="figures__row">
        {images.map((path) => (
          <button key={path} type="button" className="figures__item" title={`Open ${path}`} onClick={() => onOpen?.(path)}>
            <OutputImage config={config} path={path} className="figures__img" />
            <span className="figures__name">{path.split("/").pop()}</span>
          </button>
        ))}
      </div>
    </figure>
  );
}
