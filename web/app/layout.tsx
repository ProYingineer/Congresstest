import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "台灣國會純數據監督平台",
  description: "完全由政府一手原始資料驅動、可一鍵溯源的立法委員問政數據。不打總分、不貼標籤。",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-Hant-TW">
      <body className="min-h-screen bg-slate-50 text-slate-900">
        <header className="border-b border-slate-200 bg-white">
          <nav className="mx-auto flex max-w-7xl items-center gap-6 px-4 py-3">
            <Link href="/" className="font-semibold">台灣國會純數據監督平台</Link>
            <Link href="/" className="text-sm text-slate-600 hover:text-slate-900">排行（自訂權重）</Link>
            <Link href="/methodology/" className="text-sm text-slate-600 hover:text-slate-900">方法與溯源</Link>
          </nav>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-6">{children}</main>
        <footer className="mx-auto max-w-7xl px-4 py-8 text-xs text-slate-500">
          資料來源：立法院公報、議事及公報資訊網，經 LYAPI（ly.govapi.tw）轉為機器可讀格式。
          本站所有數字皆可連回原始文件；爬蟲、規則與 SQL 全部開源。
        </footer>
      </body>
    </html>
  );
}
