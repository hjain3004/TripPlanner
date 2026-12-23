import type { Metadata } from "next";
import localFont from "next/font/local";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Providers } from "./providers";
import { MSWProvider } from "@/mocks/MSWProvider";
import { PageTransition } from "@/components/product/page-transition";
import { resolveTheme } from "@/lib/theme/resolver";
import "./globals.css";

// Self-hosted (OFL, licences beside the files). next/font/google made every build depend on the
// URL form Google returned that minute: Turbopack rejects `/l/font?kit=…&skey=…` URLs.
const manrope = localFont({
  src: "../fonts/manrope-latin-var.woff2",
  variable: "--font-manrope",
  weight: "400 700",
});

// The destination packs still use the three faces below; the app itself is set in Manrope.
const poiretOne = localFont({
  src: "../fonts/poiret-one-regular.woff2",
  variable: "--font-poiret-one",
  weight: "400",
  preload: false,
});

const schibstedGrotesk = localFont({
  src: "../fonts/schibsted-grotesk-variable.woff2",
  variable: "--font-schibsted-grotesk",
  weight: "400 700",
  preload: false,
});

const robotoMono = localFont({
  src: "../fonts/roboto-mono-variable.woff2",
  variable: "--font-roboto-mono",
  weight: "400 500",
  preload: false,
});

export const metadata: Metadata = {
  title: "TripPlanner",
  description: "A travel planner that knows your credit cards.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const resolved = resolveTheme(null);
  const themeClass = `theme-${resolved.globalTheme}`;

  return (
    <html
      lang="en"
      data-scroll-behavior="smooth"
      className={`${themeClass} ${manrope.variable} ${schibstedGrotesk.variable} ${robotoMono.variable} ${poiretOne.variable}`}
    >
      <body>
        <TooltipProvider>
          <Providers>
            <MSWProvider>
              <main>
                <PageTransition>{children}</PageTransition>
              </main>
            </MSWProvider>
          </Providers>
        </TooltipProvider>
      </body>
    </html>
  );
}
