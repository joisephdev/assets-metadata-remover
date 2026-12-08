import { useEffect, useRef } from "react";

interface TurnstileApi {
  render: (
    element: HTMLElement,
    options: {
      sitekey: string;
      theme?: "auto" | "light" | "dark";
      callback: (token: string) => void;
      "expired-callback"?: () => void;
      "error-callback"?: () => void;
    },
  ) => string;
  reset: (widgetId?: string) => void;
  remove: (widgetId: string) => void;
}

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

interface TurnstileWidgetProps {
  siteKey: string;
  onToken: (token: string) => void;
  onError?: () => void;
}

export function TurnstileWidget({ siteKey, onToken, onError }: TurnstileWidgetProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const widgetRef = useRef<string | null>(null);
  const callbacks = useRef({ onToken, onError });

  callbacks.current = { onToken, onError };

  useEffect(() => {
    if (!siteKey) return;
    let cancelled = false;
    let timer: number | undefined;

    const mount = (): boolean => {
      if (cancelled || !window.turnstile || !containerRef.current) return false;
      if (widgetRef.current) return true;
      widgetRef.current = window.turnstile.render(containerRef.current, {
        sitekey: siteKey,
        theme: "auto",
        callback: (token) => callbacks.current.onToken(token),
        "expired-callback": () => callbacks.current.onToken(""),
        "error-callback": () => {
          callbacks.current.onToken("");
          callbacks.current.onError?.();
        },
      });
      return true;
    };

    if (window.turnstile) {
      mount();
    } else if (!document.querySelector("script[data-turnstile]")) {
      const script = document.createElement("script");
      script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.async = true;
      script.defer = true;
      script.dataset.turnstile = "true";
      script.addEventListener("load", () => mount(), { once: true });
      document.head.appendChild(script);
    } else {
      timer = window.setInterval(() => {
        if (mount() && timer !== undefined) window.clearInterval(timer);
      }, 200);
    }

    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearInterval(timer);
      if (widgetRef.current && window.turnstile) {
        window.turnstile.remove(widgetRef.current);
        widgetRef.current = null;
      }
    };
  }, [siteKey]);

  return <div className="turnstile" ref={containerRef} />;
}
