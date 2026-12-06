import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = { title: "TMBill 360 — Enterprise RAG Platform", description: "The Unified Knowledge Platform for TMBill Teams" };
export default function RootLayout({ children }: { children: React.ReactNode }) { return (<html lang="en"><body className="min-h-screen flex flex-col">{children}</body></html>); }
