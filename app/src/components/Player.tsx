import { forwardRef, useImperativeHandle, useRef } from "react";
import { formatTime, watchUrl } from "../lib";
import type { Source } from "../types";

export interface PlayerHandle {
  /** Seek to a source-relative time. The interval offset is added here. */
  seek(relativeSeconds: number): void;
}

interface Props {
  source: Source;
  current: number | null;
}

function command(frame: HTMLIFrameElement | null, func: string, args: unknown[] = []) {
  frame?.contentWindow?.postMessage(JSON.stringify({ event: "command", func, args }), "*");
}

export const Player = forwardRef<PlayerHandle, Props>(function Player({ source, current }, ref) {
  const frame = useRef<HTMLIFrameElement>(null);

  useImperativeHandle(ref, () => ({
    seek(relative) {
      command(frame.current, "seekTo", [source.offsetSeconds + relative, true]);
      command(frame.current, "playVideo");
    },
  }));

  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const src = `https://www.youtube-nocookie.com/embed/${source.youtubeId}?enablejsapi=1&rel=0&modestbranding=1&origin=${encodeURIComponent(origin)}`;
  const fallback = watchUrl(source.url, source.offsetSeconds, current ?? 0);

  return (
    <figure className="player">
      <div className="player-frame">
        <iframe
          ref={frame}
          title={`${source.title}, official YouTube video`}
          src={src}
          allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
          referrerPolicy="strict-origin-when-cross-origin"
          allowFullScreen
        />
      </div>
      <figcaption className="player-caption">
        <span>
          {source.title}, {source.publisher}
        </span>
        <a href={fallback} target="_blank" rel="noopener noreferrer">
          {current === null ? "Open on YouTube" : `Open at ${formatTime(current)} on YouTube`}
        </a>
      </figcaption>
    </figure>
  );
});
