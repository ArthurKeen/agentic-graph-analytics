import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { GeistMono } from "geist/font/mono";
import "./styles.css";

// Inter and Geist Mono are the Arango design system's two faces. They are
// loaded here rather than named in CSS alone: styles.css asked for Inter but
// nothing ever fetched it, so every machine without Inter installed fell back
// to system-ui and the app rendered in the wrong typeface.
//
// next/font and the geist package both self-host, emitting the files into the
// static export under the mount prefix. A fonts.googleapis.com link would put
// a third-party request behind the platform gateway instead.
// The variable is --font-inter, not --aga-font-sans: next/font defines it in a
// class on <html>, which has the same specificity as :root, so a fallback
// declared there would simply win by source order and the self-hosted file
// would be preloaded and then never used. styles.css composes the two instead.
const inter = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter"
});

export const metadata: Metadata = {
  title: "Arango Graph Analytics Workspace",
  description: "Arango workspace for graph analytics workflows"
};

export default function RootLayout({
  children
}: {
  children: React.ReactNode;
}) {
  return (
    // suppressHydrationWarning: the inline script below sets `data-theme` on
    // <html> before React hydrates, so the client markup legitimately differs
    // from the server's. Without this React logs "Extra attributes from the
    // server: data-theme" on every load. Scoped to this element only, so real
    // hydration mismatches elsewhere still surface.
    <html
      lang="en"
      suppressHydrationWarning
      className={`${inter.variable} ${GeistMono.variable}`}
    >
      <head>
        {/* Apply the stored theme before first paint so a dark-mode user does
            not get a white flash while React hydrates. Light is the default,
            and :root already carries the light palette, so no attribute is
            needed for it. */}
        <script
          dangerouslySetInnerHTML={{
            __html:
              "(function(){try{var t=localStorage.getItem('aga-theme');" +
              "if(t==='dark'||t==='light'){" +
              "document.documentElement.setAttribute('data-theme',t);}}catch(e){}})();"
          }}
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
