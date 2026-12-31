import Hls from "hls.js";
import { useEffect, useRef, useState } from "react";
import { RefreshCw, TriangleAlert } from "lucide-react";

import type { CctvCameraLive } from "@/types/api";

interface CctvLivePlayerProps {
  stream: CctvCameraLive;
}

/**
 * Play a browser-safe CCTV live stream.
 * - hls: native HLS when supported, otherwise hls.js
 * - http: direct native video (for example an MP4 or MJPEG URL)
 */
export function CctvLivePlayer({ stream }: CctvLivePlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !stream.available) {
      return;
    }
    setError(null);
    setPlaying(false);

    let hls: Hls | null = null;
    let cancelled = false;
    let removeMedia: (() => void) | null = null;

    const fail = (message: string) => {
      if (!cancelled) {
        setError(message);
      }
    };

    const startPlayback = () => {
      void video.play().catch(() => {
        // Autoplay can be blocked. The controls let the user start playback.
      });
    };

    if (stream.stream_protocol === "hls") {
      if (video.canPlayType("application/vnd.apple.mpegurl")) {
        const onError = () => fail("The live stream stopped or cannot be played.");
        video.src = stream.stream_url;
        video.addEventListener("error", onError);
        removeMedia = () => {
          video.removeEventListener("error", onError);
          video.removeAttribute("src");
          video.load();
        };
        startPlayback();
      } else if (Hls.isSupported()) {
        hls = new Hls({ liveDurationInfinity: true });
        hls.on(Hls.Events.ERROR, (_event, data) => {
          if (data.fatal) {
            fail("The live stream could not be loaded. Check that the camera is online.");
          }
        });
        hls.loadSource(stream.stream_url);
        hls.attachMedia(video);
        removeMedia = () => {
          hls?.destroy();
          video.removeAttribute("src");
          video.load();
        };
      } else {
        fail("This browser cannot play HLS video.");
      }
    } else if (stream.stream_protocol === "http") {
      const onError = () => fail("The live stream stopped or cannot be played.");
      video.src = stream.stream_url;
      video.addEventListener("error", onError);
      removeMedia = () => {
        video.removeEventListener("error", onError);
        video.removeAttribute("src");
        video.load();
      };
      startPlayback();
    } else {
      fail("This stream protocol is not supported in the browser.");
    }

    return () => {
      cancelled = true;
      removeMedia?.();
    };
  }, [stream, attempt]);

  if (!stream.available) {
    return (
      <div className="flex aspect-video items-center justify-center bg-slate-950 px-4 text-center text-xs text-slate-300">
        The live stream is not available for this camera.
      </div>
    );
  }

  return (
    <div className="relative aspect-video w-full bg-black">
      <video
        ref={videoRef}
        controls
        muted
        playsInline
        autoPlay
        onPlaying={() => setPlaying(true)}
        onWaiting={() => setPlaying(false)}
        className="h-full w-full object-contain"
      />
      {!error && !playing ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/50 text-xs text-slate-200">
          Connecting to live stream...
        </div>
      ) : null}
      {error ? (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/80 px-4 text-center">
          <TriangleAlert size={20} className="text-amber-400" />
          <p className="text-xs text-slate-200">{error}</p>
          <button
            type="button"
            onClick={() => setAttempt((value) => value + 1)}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-white/20"
          >
            <RefreshCw size={13} />
            Retry
          </button>
        </div>
      ) : null}
    </div>
  );
}
