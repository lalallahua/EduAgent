import type { Metadata } from "next";
import { cookies } from "next/headers";
import { languageCookie, readLocale, translate } from "../../../../packages/shared-types/src/language";
import { AccountGate } from "./account";
import { LanguageProvider } from "./language";
import "../../../../packages/ui/src/tokens.css";
import "./globals.css";

const title = "EduAgent Course Workspace";

async function currentLocale() {
  return readLocale((await cookies()).get(languageCookie)?.value);
}

export async function generateMetadata(): Promise<Metadata> {
  const locale = await currentLocale();
  return {
    title: translate(locale, title),
    description: translate(locale, "Create a course or learn at your own pace with EduAgent."),
  };
}

export default async function RootLayout({ children }: LayoutProps<"/">) {
  const locale = await currentLocale();
  return (
    <html lang={locale} className="h-full antialiased">
      <body className="min-h-full flex flex-col">
        <LanguageProvider initialLocale={locale} title={title}><AccountGate>{children}</AccountGate></LanguageProvider>
      </body>
    </html>
  );
}
