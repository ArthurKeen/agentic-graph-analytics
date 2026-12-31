"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { placeHint } from "@/lib/hintPlacement";

const SHOW_AFTER_MS = 350;
const HIDE_AFTER_MS = 120;
const BUBBLE_ID = "aga-hint";

/** Hint bubbles for every element that carries `data-hint`.
 *
 * One listener on the document rather than a wrapper around each control, so
 * a hint is one attribute and the bubble looks and behaves the same all over.
 * Opens on hover or keyboard focus. The pointer can move onto the bubble, and
 * Escape closes it (WCAG 1.4.13). */
export function HintLayer() {
  const [target, setTarget] = useState<HTMLElement | null>(null);
  const [position, setPosition] = useState<{ left: number; top: number } | null>(null);
  const bubbleRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let shown: HTMLElement | null = null;

    const show = (next: HTMLElement | null, delay: number) => {
      clearTimeout(timer);
      if (next === shown) {
        return;
      }
      timer = setTimeout(() => {
        shown = next?.isConnected ? next : null;
        setPosition(null);
        setTarget(shown);
      }, delay);
    };
    const hinted = (event: Event) =>
      event.target instanceof Element
        ? event.target.closest<HTMLElement>("[data-hint]")
        : null;

    const onPointerOver = (event: PointerEvent) => {
      // Touch has no hover: a tap would leave the bubble covering the result.
      if (event.pointerType === "touch") {
        return;
      }
      if (bubbleRef.current?.contains(event.target as Node)) {
        clearTimeout(timer);
        return;
      }
      const next = hinted(event);
      show(next, next ? SHOW_AFTER_MS : HIDE_AFTER_MS);
    };
    const onFocusIn = (event: FocusEvent) => {
      const next = hinted(event);
      show(next && (event.target as Element).matches(":focus-visible") ? next : null, 0);
    };
    const close = () => show(null, 0);
    const onScroll = () => {
      // Only an open bubble is in the wrong place now.
      if (shown) {
        close();
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        close();
      }
    };

    document.addEventListener("pointerover", onPointerOver);
    document.addEventListener("focusin", onFocusIn);
    document.addEventListener("focusout", close);
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("scroll", onScroll, true);
    document.documentElement.addEventListener("pointerleave", close);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("pointerover", onPointerOver);
      document.removeEventListener("focusin", onFocusIn);
      document.removeEventListener("focusout", close);
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("scroll", onScroll, true);
      document.documentElement.removeEventListener("pointerleave", close);
    };
  }, []);

  useLayoutEffect(() => {
    if (!target || !bubbleRef.current) {
      return;
    }
    const { width, height } = bubbleRef.current.getBoundingClientRect();
    setPosition(
      placeHint(
        target.getBoundingClientRect(),
        { width, height },
        { width: document.documentElement.clientWidth, height: window.innerHeight },
        target.closest("[role='menu'], .asset-explorer") !== null
      )
    );
    const before = target.getAttribute("aria-describedby");
    target.setAttribute("aria-describedby", [before, BUBBLE_ID].filter(Boolean).join(" "));
    return () => {
      if (before) {
        target.setAttribute("aria-describedby", before);
      } else {
        target.removeAttribute("aria-describedby");
      }
    };
  }, [target]);

  const text = target?.dataset.hint;
  if (!text) {
    return null;
  }
  return (
    <div
      ref={bubbleRef}
      id={BUBBLE_ID}
      role="tooltip"
      className="hint-bubble"
      style={{
        left: position?.left ?? 0,
        top: position?.top ?? 0,
        // Hidden for the one frame before it is measured.
        visibility: position ? "visible" : "hidden"
      }}
    >
      {text}
    </div>
  );
}

/** A word that needs explaining. Underlined, so people can tell it has a hint,
 * and focusable, so the keyboard reaches it. */
export function Term({ hint, children }: { hint?: string; children: ReactNode }) {
  return hint ? (
    <span className="term" data-hint={hint} tabIndex={0}>
      {children}
    </span>
  ) : (
    <>{children}</>
  );
}
