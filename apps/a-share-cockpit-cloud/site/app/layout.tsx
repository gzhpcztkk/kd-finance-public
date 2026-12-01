import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "KD A股研究驾驶舱 · 私有只读入口",
  description: "仅所有者可访问的驾驶舱入口；原服务离线时明确失败。",
  icons: {
    icon: "/favicon.svg",
    shortcut: "/favicon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body className="antialiased">{children}</body>
    </html>
  );
}
