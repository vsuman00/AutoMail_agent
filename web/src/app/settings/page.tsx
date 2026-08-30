import {
  Badge,
  Card,
  Flash,
  PageHeader,
  btnCls,
  inputCls,
  labelCls,
} from "@/components/ui";
import { apiGet } from "@/lib/api";
import {
  createSendingIdentityAction,
  setSheetAction,
  updateSendingIdentityAction,
  verifyGmailAction,
} from "@/lib/actions";
import type { SettingsStatus } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const status = await apiGet<SettingsStatus>("/api/v1/settings");

  const API_URL = (
    process.env.AUTOMAIL_API_URL ?? "http://127.0.0.1:8000"
  ).replace(/\/$/, "");
  const WEB_URL = (
    process.env.AUTOMAIL_WEB_URL ?? "http://localhost:3000"
  ).replace(/\/$/, "");
  const gmailConnectUrl = `${API_URL}/ui/settings/gmail/connect?return=${encodeURIComponent(
    `${WEB_URL}/settings`,
  )}`;
  const sheetsConnectUrl = `${API_URL}/ui/settings/sheets/connect?return=${encodeURIComponent(
    `${WEB_URL}/settings`,
  )}`;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Integration Settings"
        description="OAuth connections and infrastructure configuration. Tokens are secured in the OS Keychain and never stored in plain text."
      />

      <Flash ok={params.ok} error={params.error} />

      <div className="grid gap-8 lg:grid-cols-[1fr_380px]">
        {/* Integration Cards */}
        <div className="space-y-6">
          <Card
            title="Sending Identities"
            subtitle="Choose the From address used by each campaign"
          >
            <div className="space-y-5">
              {status.sending_identities.length === 0 ? (
                <p className="rounded-lg border border-amber-900/60 bg-amber-950/30 p-3 text-sm text-amber-200">
                  No sender is configured. Add one before creating a campaign.
                </p>
              ) : (
                status.sending_identities.map((identity) => {
                  const updateAction = updateSendingIdentityAction.bind(
                    null,
                    identity.id,
                  );
                  return (
                    <form
                      action={updateAction}
                      className="space-y-3 rounded-lg border border-[#262626] bg-[#0d0d0d] p-4"
                      key={identity.id}
                    >
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-sm font-semibold text-white">
                          {identity.email}
                        </span>
                        <Badge
                          tone={
                            identity.health === "healthy" &&
                            identity.matches_connected_gmail
                              ? "green"
                              : "amber"
                          }
                          dot
                        >
                          {identity.health === "healthy" &&
                          identity.matches_connected_gmail
                            ? "Ready"
                            : identity.health === "auth_failed"
                              ? "Reconnect Gmail"
                              : identity.health.replace("_", " ")}
                        </Badge>
                      </div>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <div>
                          <label className={labelCls} htmlFor={`sender-email-${identity.id}`}>
                            Email address
                          </label>
                          <input
                            className={inputCls}
                            defaultValue={identity.email}
                            id={`sender-email-${identity.id}`}
                            name="email"
                            required
                            type="email"
                          />
                        </div>
                        <div>
                          <label className={labelCls} htmlFor={`sender-name-${identity.id}`}>
                            Display name
                          </label>
                          <input
                            className={inputCls}
                            defaultValue={identity.display_name}
                            id={`sender-name-${identity.id}`}
                            maxLength={200}
                            name="display_name"
                            required
                          />
                        </div>
                      </div>
                      <div>
                        <label className={labelCls} htmlFor={`sender-address-${identity.id}`}>
                          Physical postal address
                        </label>
                        <input
                          className={inputCls}
                          defaultValue={identity.physical_postal_address}
                          id={`sender-address-${identity.id}`}
                          maxLength={1000}
                          name="physical_postal_address"
                          required
                        />
                      </div>
                      <button className={btnCls.secondary} type="submit">
                        Save sender
                      </button>
                    </form>
                  );
                })
              )}

              <form action={createSendingIdentityAction} className="space-y-3 border-t border-[#262626] pt-5">
                <h3 className="text-sm font-semibold text-white">Add another sender</h3>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className={labelCls} htmlFor="new-sender-email">
                      Email address
                    </label>
                    <input className={inputCls} id="new-sender-email" name="email" required type="email" />
                  </div>
                  <div>
                    <label className={labelCls} htmlFor="new-sender-name">
                      Display name
                    </label>
                    <input className={inputCls} id="new-sender-name" maxLength={200} name="display_name" required />
                  </div>
                </div>
                <div>
                  <label className={labelCls} htmlFor="new-sender-address">
                    Physical postal address
                  </label>
                  <input className={inputCls} id="new-sender-address" maxLength={1000} name="physical_postal_address" required />
                </div>
                <button className={btnCls.primary} type="submit">
                  Add sending identity
                </button>
              </form>

              {status.gmail_active ? (
                <p className="text-xs leading-5 text-zinc-400">
                  Gmail only permits the verified connected account as the From address.
                  After adding or changing an email, connect or reauthorize Gmail with that
                  same account before sending. Existing approved drafts remain hash-bound
                  to the old address and must be prepared and approved again.
                </p>
              ) : null}
            </div>
          </Card>

          <Card
            title="Gmail Integration"
            subtitle="Primary transport account for delivery"
          >
            <div className="space-y-4">
              <div className="flex items-center justify-between rounded-lg border border-[#262626] bg-[#0d0d0d] p-4">
                <div className="flex items-center gap-3">
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#222222] text-base">
                    ✉
                  </span>
                  <div>
                    <div className="font-semibold text-white">
                      {status.gmail.account_email || "Google Workspace / Gmail"}
                    </div>
                    <div className="text-xs text-zinc-400">
                      Verified:{" "}
                      {status.gmail.last_verified_at ?? "Not yet verified"}
                    </div>
                  </div>
                </div>
                <Badge tone={status.gmail.connected ? "green" : "red"} dot>
                  {status.gmail.connected ? "Connected" : "Disconnected"}
                </Badge>
              </div>

              <div className="flex flex-wrap gap-2.5">
                <form method="post" action={gmailConnectUrl}>
                  <button className={btnCls.primary} type="submit">
                    Connect / Reauthorize Gmail
                  </button>
                </form>
                <form action={verifyGmailAction}>
                  <button className={btnCls.secondary} type="submit">
                    Test Connection
                  </button>
                </form>
              </div>
            </div>
          </Card>

          <Card
            title="Google Sheets Integration"
            subtitle="Live bidirectional spreadsheet sync"
          >
            <div className="space-y-4">
              <div className="flex items-center justify-between rounded-lg border border-[#262626] bg-[#0d0d0d] p-4">
                <div className="flex items-center gap-3">
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#222222] text-base">
                    ⊞
                  </span>
                  <div>
                    <div className="font-semibold text-white">
                      {status.sheets.document
                        ? status.sheets.document.external_id
                        : "Google Sheets Account"}
                    </div>
                    <div className="text-xs text-zinc-400">
                      {status.sheets.document
                        ? `Tab: ${status.sheets.document.sheet_tab} · State: ${status.sheets.document.sync_state}`
                        : "No active sheet linked"}
                    </div>
                  </div>
                </div>
                <Badge tone={status.sheets.connected ? "green" : "red"} dot>
                  {status.sheets.connected ? "Connected" : "Disconnected"}
                </Badge>
              </div>

              <div className="flex flex-wrap gap-2.5">
                <form method="post" action={sheetsConnectUrl}>
                  <button className={btnCls.secondary} type="submit">
                    Connect Sheets Account
                  </button>
                </form>
              </div>
            </div>
          </Card>
        </div>

        {/* Configuration & Diagnostics */}
        <div className="space-y-6">
          <Card
            title="Link Spreadsheet"
            subtitle="Attach external Google Sheet"
          >
            <form className="space-y-4" action={setSheetAction}>
              <div>
                <label className={labelCls}>Google Sheet URL or ID</label>
                <input
                  name="link"
                  className={inputCls}
                  required
                  placeholder="https://docs.google.com/spreadsheets/d/..."
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelCls}>Tab Name</label>
                  <input
                    name="sheet_tab"
                    defaultValue="Sheet1"
                    className={inputCls}
                  />
                </div>
                <div>
                  <label className={labelCls}>Title</label>
                  <input
                    name="title"
                    placeholder="e.g. Q3 Leads"
                    className={inputCls}
                  />
                </div>
              </div>
              <div>
                <label className={labelCls}>Column Mapping</label>
                <input
                  name="header_map"
                  className={inputCls}
                  placeholder="email=C,name=B,company=E,title=D"
                />
              </div>
              <button className={`${btnCls.primary} w-full`} type="submit">
                Register & Verify Sheet
              </button>
            </form>
          </Card>

          <Card title="Runtime Diagnostics" subtitle="Environment flags">
            <table className="w-full text-xs">
              <tbody className="divide-y divide-[#222222]">
                <tr>
                  <td className="py-2 text-zinc-400">Environment</td>
                  <td className="py-2 text-right font-mono text-white">
                    {status.env}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 text-zinc-400">Mail Provider</td>
                  <td className="py-2 text-right font-mono text-white">
                    {status.provider_kind}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 text-zinc-400">Sheets Provider</td>
                  <td className="py-2 text-right font-mono text-white">
                    {status.sheets_kind}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 text-zinc-400">Killswitch Enabled</td>
                  <td className="py-2 text-right font-mono text-white">
                    {String(status.sending_enabled)}
                  </td>
                </tr>
                <tr>
                  <td className="py-2 text-zinc-400">PDF Attachments</td>
                  <td className="py-2 text-right">
                    <Badge
                      tone={
                        status.provider_capabilities.supports_pdf_attachments
                          ? "green"
                          : "zinc"
                      }
                      dot
                    >
                      {status.provider_capabilities.supports_pdf_attachments
                        ? "Supported"
                        : "Disabled"}
                    </Badge>
                  </td>
                </tr>
              </tbody>
            </table>
          </Card>
        </div>
      </div>
    </div>
  );
}
