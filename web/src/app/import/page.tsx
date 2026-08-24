import { ImportForm, ManualImportForm } from "@/components/import-form";
import { Card, PageHeader } from "@/components/ui";

export default function ImportPage() {
  return (
    <>
      <PageHeader
        title="Import contacts"
        description="Upload a CSV or XLSX contact sheet. Rows are validated (syntax, MX, disposable domains), deduplicated against the suppression list, and quarantined with reasons — never silently dropped."
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <Card title="Upload">
          <ImportForm />
        </Card>
        <Card title="Manual or paste-grid intake">
          <ManualImportForm />
        </Card>
        <Card title="Expected columns">
          <ul className="space-y-1.5 text-sm text-zinc-400">
            <li>
              <code className="text-emerald-300">email</code> — required (aliases: e-mail, mail,
              work email)
            </li>
            <li>
              <code className="text-emerald-300">name</code> — contact/recruiter name
            </li>
            <li>
              <code className="text-emerald-300">company</code> — employer / organization
            </li>
            <li>
              <code className="text-emerald-300">title</code> — job title / role
            </li>
            <li>
              <code className="text-emerald-300">region</code> — country code (drives jurisdiction
              policy)
            </li>
          </ul>
          <p className="mt-3 text-xs text-zinc-500">
            Every original column is preserved as an encrypted contact attribute. Max 5 MiB / 5000
            rows per upload.
          </p>
        </Card>
      </div>
    </>
  );
}
