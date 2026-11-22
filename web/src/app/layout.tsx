import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "TaxPilot — AI-Powered Pakistan Tax Intelligence & Compliance",
  description:
    "Deterministic FBR TY2026/TY2027 tax computation, Sec 116 wealth reconciliation, Document AI, ML analytics, grounded legal copilot, and IRIS-aligned filing export.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body
        className={`${geistSans.variable} ${geistMono.variable} bg-[#F8F7F4] text-[#111827] antialiased`}
      >
        {children}
      </body>
    </html>
  );
}
