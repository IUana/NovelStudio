import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Novel Studio · 逐霜创作台",
  description: "基于确定性状态机与时态 Canon 记忆的多 Agent 长篇小说工作台",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" className="h-full antialiased">
      <body className="h-full overflow-hidden select-none">{children}</body>
    </html>
  );
}
