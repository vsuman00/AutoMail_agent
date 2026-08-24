import { Badge, Card, Flash, PageHeader, btnCls, inputCls, labelCls } from "@/components/ui";
import { apiGet } from "@/lib/api";
import { verifyGmailAction, setSheetAction, verifySheetAction } from "@/lib/actions";
import type { SettingsStatus } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const status = await apiGet<SettingsStatus>("/api/v1/settings");

  const API_URL = (process.env.AUTOMAIL_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const WEB_URL = (process.env.AUTOMAIL_WEB_URL ?? "http://localhost:3000").replace(/\/$/, "");
  const gmailConnectUrl = `${API_URL}/ui/settings/gmail/connect?return=${encodeURIComponent(
    `${WEB_URL}/settings`,
  )}`;
  const sheetsConnectUrl = `${API_URL}/ui/settings/sheets/connect?return=${encodeURIComponent(
    `${WEB_URL}/settings`,
  )}`;

  return (
    <>
      <PageHeader
        title="Settings — Integrations"
        description="Manage the Gmail account used for sending and the Google Sheet used for your contact data — all from here, no make commands. Every account connection opens a fresh Google consent; only the refresh token is stored in your macOS Keychain (never shown here)."
      />

      <Flash ok={params.ok} error={params.error} />

      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <div className="space-y-6">
          <Card title="Gmail — sending account">
            <ul className="space-y-2 text-sm text-zinc-400">
              <li className="flex items-center gap-2">
                Status:
                <Badge tone={status.gmail.connected ? "green" : "red"}>
                  {status.gmail.connected ? "connected" : "not connected"}
                </Badge>
                {status.gmail.account_email ? (
                  <>
                    {" "}
                    · <b>{status.gmail.account_email}</b>
                  </>
                ) : null}
              </li>
              <li>Last verified: {status.gmail.last_verified_at ?? "never"}</li>
              <li>
                Adapter active:{" "}
                <Badge tone={status.gmail_active ? "green" : "amber"}>
                  {status.gmail_active ? "yes" : "no (needs staging/prod env)"}
                </Badge>
              </li>
            </ul>
            <div className="mt-4 flex flex-wrap gap-2">
              <form method="post" action={gmailConnectUrl}>
                <button className={btnCls.primary} type="submit">
                  Connect / Change Gmail
                </button>
              </form>
              <form action={verifyGmailAction}>
                <button className={btnCls.ghost} type="submit">
                  Verify Gmail
                </button>
              </form>
            </div>
            <p className="mt-3 text-xs text-zinc-600">
              Verifying calls Google live (no worker). Changing the account always asks for a
              fresh consent.
            </p>
          </Card>

          <Card title="Google Sheets — contact data">
            <ul className="space-y-2 text-sm text-zinc-400">
              <li className="flex items-center gap-2">
                Status:
                <Badge tone={status.sheets.connected ? "green" : "red"}>
                  {status.sheets.connected ? "connected" : "not connected"}
                </Badge>
                {status.sheets.document ? (
                  <>
                    {" "}
                    · <b>{status.sheets.document.external_id}</b>
                    {" "}
                    (tab <code>{status.sheets.document.sheet_tab}</code>, state{" "}
                    {status.sheets.document.sync_state})
                  </>
                ) : null}
              </li>
              <li>
                Adapter active:{" "}
                <Badge tone={status.sheets_active ? "green" : "amber"}>
                  {status.sheets_active ? "yes" : "no (needs staging/prod env)"}
                </Badge>
              </li>
            </ul>
            <div className="mt-4 flex flex-wrap gap-2">
              <form method="post" action={sheetsConnectUrl}>
                <button className={btnCls.primary} type="submit">
                  Connect / Change Sheets account
                </button>
              </form>
            </div>
            <p className="mt-3 text-xs text-zinc-600">
              The OAuth round-trip returns you here after consent.
            </p>
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Attach your sheet link">
            <form className="flex flex-col gap-4" action={setSheetAction}>
              <div>
                <label className={labelCls}>Sheet link (full URL or just the id)</label>
                <input
                  name="link"
                  className={inputCls}
                  required
                  placeholder="https://docs.google.com/spreadsheets/d/<ID>/edit"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelCls}>Tab name</label>
                  <input name="sheet_tab" defaultValue="Sheet1" className={inputCls} />
                </div>
                <div>
                  <label className={labelCls}>Title</label>
                  <input name="title" className={inputCls} />
                </div>
              </div>
              <div>
                <label className={labelCls}>
                  Header map (semantic field = column letter)
                </label>
                <input
                  name="header_map"
                  className={inputCls}
                  placeholder="email=C,name=B,company=E,title=D"
                />
              </div>
              <button className={btnCls.primary} type="submit">
                Register &amp; verify sheet
              </button>
            </form>

            <form className="mt-4 flex flex-col gap-3" action={verifySheetAction}>
              <div className="flex gap-2">
                <input
                  name="link"
                  className={inputCls}
                  placeholder="sheet link or id to verify"
                />
                <input
                  name="sheet_tab"
                  defaultValue="Sheet1"
                  className="w-32 rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-200"
                />
              </div>
              <button className={btnCls.ghost} type="submit">
                Verify sheet
              </button>
            </form>
          </Card>

          <Card title="Environment (read-only)">
            <table className="w-full text-sm">
              <tbody>
                <tr className="border-b border-zinc-800/60">
                  <td className="py-1.5 pr-3 text-zinc-500">env</td>
                  <td className="py-1.5">
                    <code>{status.env}</code>
                  </td>
                </tr>
                <tr className="border-b border-zinc-800/60">
                  <td className="py-1.5 pr-3 text-zinc-500">provider_kind</td>
                  <td className="py-1.5">
                    <code>{status.provider_kind}</code>
                  </td>
                </tr>
                <tr className="border-b border-zinc-800/60">
                  <td className="py-1.5 pr-3 text-zinc-500">sheets_kind</td>
                  <td className="py-1.5">
                    <code>{status.sheets_kind}</code>
                  </td>
                </tr>
                <tr>
                  <td className="py-1.5 pr-3 text-zinc-500">sending_enabled</td>
                  <td className="py-1.5">
                    <code>{String(status.sending_enabled)}</code>
                  </td>
                </tr>
                <tr>
                  <td className="py-1.5 pr-3 text-zinc-500">PDF attachments</td>
                  <td className="py-1.5">
                    <Badge
                      tone={status.provider_capabilities.supports_pdf_attachments ? "green" : "amber"}
                    >
                      {status.provider_capabilities.supports_pdf_attachments
                        ? "supported"
                        : "not supported"}
                    </Badge>
                  </td>
                </tr>
              </tbody>
            </table>
            <p className="mt-3 text-xs text-zinc-600">
              Real sending/syncing requires env staging or prod and the matching provider
              kinds (dev refuses them by design).
            </p>
          </Card>
        </div>
      </div>
    </>
  );
}
