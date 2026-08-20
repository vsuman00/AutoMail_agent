import { SubmitButton } from "@/components/forms";
import {
  Badge,
  Card,
  EmptyState,
  Flash,
  inputCls,
  labelCls,
  PageHeader,
  tableCls,
  tdCls,
  thCls,
  trCls,
} from "@/components/ui";
import { claimAction, importClaimsAction, updateLinksAction } from "@/lib/actions";
import { apiGet } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type { Claim } from "@/lib/types";

interface ClaimsPayload {
  claims: Claim[];
  hard_gated_types: string[];
  links_allowlist?: string[];
}

export default async function ClaimsPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const { claims, hard_gated_types, links_allowlist } = await apiGet<ClaimsPayload>("/api/v1/claims");
  const unverified = claims.filter((c) => !c.verified_by_user && c.status === "active").length;
  const linksList = links_allowlist ?? [];

  return (
    <>
      <PageHeader
        title="Claim registry &amp; Profile Links"
        description="The only candidate facts and resume/portfolio links drafting agents may use. URLs in emails must be allowlisted below, and hard-gated claims must be verified before QA passes."
      />
      <Flash
        ok={
          params.ok === "links_updated"
            ? "Allowed resume / portfolio links updated successfully!"
            : params.ok?.replace(/^imported:/, "Imported claims: ")
        }
        error={params.error}
      />

      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <Card title={`All claims (${claims.length}${unverified ? `, ${unverified} unverified` : ""})`}>
          {claims.length === 0 ? (
            <EmptyState
              title="No claims yet"
              hint="Paste your resume on the right to import claims."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className={tableCls}>
                <thead>
                  <tr>
                    <th className={thCls}>Claim</th>
                    <th className={thCls}>Type</th>
                    <th className={thCls}>Status</th>
                    <th className={thCls}>Verified</th>
                    <th className={thCls}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {claims.map((claim) => (
                    <tr key={claim.id} className={trCls}>
                      <td className={`${tdCls} max-w-md`}>
                        <span className="text-zinc-200">{claim.claim_text}</span>
                        <div className="mt-0.5 text-xs text-zinc-600">
                          {claim.source}
                          {claim.source_date ? ` · ${fmtDate(claim.source_date)}` : ""}
                        </div>
                      </td>
                      <td className={tdCls}>
                        <Badge tone={claim.hard_gated ? "amber" : "zinc"}>
                          {claim.claim_type}
                          {claim.hard_gated ? " · gated" : ""}
                        </Badge>
                      </td>
                      <td className={tdCls}>
                        <Badge
                          tone={
                            claim.status === "active"
                              ? "green"
                              : claim.status === "disputed"
                                ? "red"
                                : "zinc"
                          }
                        >
                          {claim.status}
                        </Badge>
                      </td>
                      <td className={tdCls}>
                        {claim.verified_by_user ? (
                          <Badge tone="green">yes</Badge>
                        ) : (
                          <Badge tone="red">no</Badge>
                        )}
                      </td>
                      <td className={tdCls}>
                        <form
                          action={claimAction.bind(null, claim.id)}
                          className="flex flex-wrap gap-1.5"
                        >
                          {!claim.verified_by_user ? (
                            <SubmitButton name="action" value="verify" variant="primary" className="px-2 py-1 text-xs">
                              Verify
                            </SubmitButton>
                          ) : null}
                          {claim.status === "active" ? (
                            <>
                              <SubmitButton name="action" value="dispute" variant="warn" className="px-2 py-1 text-xs">
                                Dispute
                              </SubmitButton>
                              <SubmitButton name="action" value="retire" variant="ghost" className="px-2 py-1 text-xs">
                                Retire
                              </SubmitButton>
                            </>
                          ) : (
                            <SubmitButton name="action" value="reactivate" variant="ghost" className="px-2 py-1 text-xs">
                              Reactivate
                            </SubmitButton>
                          )}
                        </form>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <div className="space-y-6">
          <Card title="Allowed Resume &amp; Profile Links">
            <form action={updateLinksAction} className="space-y-3">
              <div>
                <label htmlFor="links" className={labelCls}>
                  Allowed URLs (Resume PDF link, LinkedIn, Portfolio)
                </label>
                <textarea
                  id="links"
                  name="links"
                  rows={4}
                  defaultValue={linksList.join("\n")}
                  placeholder={
                    "https://drive.google.com/your-resume-pdf\nhttps://linkedin.com/in/yourprofile\nhttps://github.com/yourname"
                  }
                  className={`${inputCls} resize-y font-mono text-xs`}
                />
              </div>
              <p className="text-xs text-zinc-500">
                Any link you want to include in outreach emails (e.g. Google Drive Resume PDF, Notion portfolio, GitHub) must be listed here.
              </p>
              <SubmitButton className="w-full">Save Allowed Links</SubmitButton>
            </form>
          </Card>

          <Card title="Import claims from resume">
            <form action={importClaimsAction} className="space-y-3">
              <div>
                <label htmlFor="resume_block" className={labelCls}>
                  Resume text block
                </label>
                <textarea
                  id="resume_block"
                  name="resume_block"
                  required
                  rows={10}
                  placeholder={
                    "Paste resume bullets here — one per line.\nSection headers and short lines are skipped.\nNo LLM involved: parsing is deterministic."
                  }
                  className={`${inputCls} resize-y font-mono text-xs`}
                />
              </div>
              <p className="text-xs text-zinc-500">
                Parsed lines land as <b className="text-zinc-300">unverified</b> claims — verify each
                one before drafting agents may use it. Hard-gated types:{" "}
                {hard_gated_types.join(", ")}.
              </p>
              <SubmitButton className="w-full">Parse &amp; import</SubmitButton>
            </form>
          </Card>
        </div>
      </div>
    </>
  );
}

