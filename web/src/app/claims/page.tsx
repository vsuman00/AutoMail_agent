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
import {
  claimAction,
  importClaimsAction,
  updateLinksAction,
} from "@/lib/actions";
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
  const { claims, links_allowlist } =
    await apiGet<ClaimsPayload>("/api/v1/claims");
  const unverified = claims.filter(
    (c) => !c.verified_by_user && c.status === "active",
  ).length;
  const linksList = links_allowlist ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Verified Claims & Profile Links"
        description="Factual grounding registry. Drafting agents are strictly constrained to factual claims verified here, and cannot hallucinate unauthorized achievements or forge unallowlisted links."
      >
        <div className="flex items-center gap-2">
          <Badge tone={unverified > 0 ? "amber" : "green"} dot>
            {unverified > 0
              ? `${unverified} Unverified`
              : "All Active Claims Verified"}
          </Badge>
        </div>
      </PageHeader>

      <Flash
        ok={
          params.ok === "links_updated"
            ? "Allowed resume and profile links updated successfully."
            : params.ok?.replace(/^imported:/, "Successfully imported claims: ")
        }
        error={params.error}
      />

      <div className="grid gap-8 lg:grid-cols-[1fr_380px]">
        {/* Claims Table */}
        <Card title={`Registered Claims (${claims.length})`}>
          {claims.length === 0 ? (
            <EmptyState
              title="No claims registered"
              hint="Import resume bullet points using the panel on the right to ground your outreach."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className={tableCls}>
                <thead>
                  <tr>
                    <th className={thCls}>Factual Proposition</th>
                    <th className={thCls}>Type</th>
                    <th className={thCls}>Verification</th>
                    <th className={`${thCls} text-right`}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {claims.map((claim) => (
                    <tr key={claim.id} className={trCls}>
                      <td className={`${tdCls} max-w-md`}>
                        <p className="font-medium text-white leading-relaxed">
                          {claim.claim_text}
                        </p>
                        <div className="mt-1 font-mono text-[11px] text-zinc-500">
                          {claim.source}{" "}
                          {claim.source_date
                            ? `· ${fmtDate(claim.source_date)}`
                            : ""}
                        </div>
                      </td>
                      <td className={tdCls}>
                        <Badge tone={claim.hard_gated ? "amber" : "zinc"}>
                          {claim.claim_type}
                          {claim.hard_gated ? " · Gated" : ""}
                        </Badge>
                      </td>
                      <td className={tdCls}>
                        {claim.verified_by_user ? (
                          <Badge tone="green" dot>
                            Verified
                          </Badge>
                        ) : (
                          <Badge tone="red" dot>
                            Unverified
                          </Badge>
                        )}
                      </td>
                      <td className={`${tdCls} text-right`}>
                        <form
                          action={claimAction.bind(null, claim.id)}
                          className="flex items-center justify-end gap-1.5"
                        >
                          {!claim.verified_by_user ? (
                            <SubmitButton
                              name="action"
                              value="verify"
                              variant="primary"
                              className="px-2.5 py-1 text-xs"
                            >
                              Verify
                            </SubmitButton>
                          ) : null}
                          {claim.status === "active" ? (
                            <>
                              <SubmitButton
                                name="action"
                                value="dispute"
                                variant="warn"
                                className="px-2.5 py-1 text-xs"
                              >
                                Dispute
                              </SubmitButton>
                              <SubmitButton
                                name="action"
                                value="retire"
                                variant="ghost"
                                className="px-2.5 py-1 text-xs"
                              >
                                Retire
                              </SubmitButton>
                            </>
                          ) : (
                            <SubmitButton
                              name="action"
                              value="reactivate"
                              variant="ghost"
                              className="px-2.5 py-1 text-xs"
                            >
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

        {/* Right Action Sidebars */}
        <div className="space-y-6">
          <Card
            title="Allowed Profile & Portfolio URLs"
            subtitle="Prevent fake link injection"
          >
            <form action={updateLinksAction} className="space-y-4">
              <div>
                <label htmlFor="links" className={labelCls}>
                  Allowed URLs (One per line)
                </label>
                <textarea
                  id="links"
                  name="links"
                  rows={4}
                  defaultValue={linksList.join("\n")}
                  placeholder={
                    "https://linkedin.com/in/username\nhttps://github.com/username\nhttps://yourdomain.com/resume.pdf"
                  }
                  className={`${inputCls} resize-y font-mono text-xs`}
                />
              </div>
              <p className="text-[11px] text-zinc-400 leading-relaxed">
                Emails with unlisted links will be automatically blocked by
                deterministic QA gates.
              </p>
              <SubmitButton variant="secondary" className="w-full">
                Save Allowed Links
              </SubmitButton>
            </form>
          </Card>

          <Card
            title="Import Resume Bullets"
            subtitle="Extract factual candidate claims"
          >
            <form action={importClaimsAction} className="space-y-4">
              <div>
                <label htmlFor="resume_block" className={labelCls}>
                  Resume Text (One bullet per line)
                </label>
                <textarea
                  id="resume_block"
                  name="resume_block"
                  required
                  rows={8}
                  placeholder={
                    "Led distributed cache migration reducing latency by 40%\nArchitected PostgreSQL multi-tenant isolation layer\nManaged team of 6 engineers across 3 time zones"
                  }
                  className={`${inputCls} resize-y font-mono text-xs`}
                />
              </div>
              <p className="text-[11px] text-zinc-400 leading-relaxed">
                Imported lines land as{" "}
                <strong className="text-zinc-200">Unverified</strong> claims.
                You must verify them before the drafting compiler will use them.
              </p>
              <SubmitButton variant="primary" className="w-full">
                Parse & Import Claims
              </SubmitButton>
            </form>
          </Card>
        </div>
      </div>
    </div>
  );
}
