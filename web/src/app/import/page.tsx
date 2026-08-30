import { ImportForm, ManualImportForm } from "@/components/import-form";
import { Card, PageHeader } from "@/components/ui";

export default function ImportPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Contacts Intake & Dedup"
        description="Upload CSV or XLSX spreadsheets. Contact rows are validated against RFC syntax, MX deliverability, and disposable email domains, then deduplicated against the global suppression list."
      />

      <div className="grid gap-8 lg:grid-cols-[1fr_360px]">
        <div className="space-y-6">
          <Card title="Upload Spreadsheet" subtitle="Accepts .csv and .xlsx files up to 5 MiB">
            <ImportForm />
          </Card>

          <Card title="Manual Entry & Paste Grid" subtitle="Add single contacts or paste raw spreadsheet data">
            <ManualImportForm />
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Supported Columns" subtitle="Automatic header mapping">
            <ul className="space-y-2.5 text-xs text-zinc-300">
              <li className="flex items-start gap-2">
                <code className="rounded bg-[#222222] px-1.5 py-0.5 font-mono text-[#faff69]">email</code>
                <span className="text-zinc-400">Required. Normalized & hashed with pepper.</span>
              </li>
              <li className="flex items-start gap-2">
                <code className="rounded bg-[#222222] px-1.5 py-0.5 font-mono text-zinc-300">name</code>
                <span className="text-zinc-400">Contact or recruiter full name.</span>
              </li>
              <li className="flex items-start gap-2">
                <code className="rounded bg-[#222222] px-1.5 py-0.5 font-mono text-zinc-300">company</code>
                <span className="text-zinc-400">Employer or target company name.</span>
              </li>
              <li className="flex items-start gap-2">
                <code className="rounded bg-[#222222] px-1.5 py-0.5 font-mono text-zinc-300">title</code>
                <span className="text-zinc-400">Job title or talent role.</span>
              </li>
              <li className="flex items-start gap-2">
                <code className="rounded bg-[#222222] px-1.5 py-0.5 font-mono text-zinc-300">region</code>
                <span className="text-zinc-400">Country code (e.g. US, EU) for jurisdiction rules.</span>
              </li>
            </ul>
            <div className="mt-4 border-t border-[#262626] pt-3 text-[11px] text-zinc-500 leading-relaxed">
              Every extra custom column in your spreadsheet is encrypted and preserved as a contact attribute.
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
