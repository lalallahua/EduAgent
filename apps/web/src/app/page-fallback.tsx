"use client";

import Link from "next/link";
import { PageHeader } from "../../../../packages/ui/src/components";
import { useLanguage } from "./language";

export function PageFallback({ kind }: { kind: "missing" | "error" }) {
  const { t } = useLanguage();
  return (
    <main className="ea-page flex flex-1 items-start justify-center">
      <section className="ea-panel ea-panel-body w-full max-w-lg space-y-4">
        <PageHeader title={t(kind === "missing" ? "Page not found" : "Unable to load this page")}
          description={t(kind === "missing" ? "Check the address or return to the home page." : "Reload the page to try again.")} />
        <div className="flex flex-wrap gap-2">
          {kind === "error" && (
            <button type="button" className="ea-button ea-button--primary"
              onClick={() => window.location.reload()}>
              {t("Reload page")}
            </button>
          )}
          <Link href="/" className="ea-button">
            {t("Back to home")}
          </Link>
        </div>
      </section>
    </main>
  );
}
