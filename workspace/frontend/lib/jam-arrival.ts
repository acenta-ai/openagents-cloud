/**
 * Where a Jam page's visitor came from, for the server's count of jam visits: the host of the page
 * that linked here and the campaign tags in the address (`utm_source`, `utm_medium`, `utm_campaign`).
 * Never a full address or a path. Jam pages load no analytics script, so the page says this to its
 * own server on the request that loads the jam (`X-Jam-From`). Kept for the tab, so a reload or a
 * move between the Jam host and the web app keeps the first answer.
 */
const KEY = 'oa-jam-from';
const OURS = /(^|\.)openagents\.org$/;

function tag(value: string | null): string {
  const clean = (value || '').trim().toLowerCase();
  return /^[\w.\- ]{1,60}$/.test(clean) ? clean : '';
}

/** `ref=<host>;src=<utm_source>;med=<utm_medium>;camp=<utm_campaign>` with the parts there are; '' when none. */
export function arrivalFrom(referrer: string, search: string, here: string): string {
  const parts: string[] = [];
  try {
    const host = referrer ? new URL(referrer).hostname.toLowerCase() : '';
    // A move inside the product (the web app forwarding to the Jam host) is not where they came from;
    // the website and its pages are.
    const inside = host === here || (OURS.test(host) && /^(workspace|jam)\./.test(host));
    if (host && !inside && /^[a-z0-9.-]{1,100}$/.test(host)) parts.push(`ref=${host}`);
  } catch { /* not an address */ }
  const query = new URLSearchParams(search);
  for (const [short, name] of [['src', 'utm_source'], ['med', 'utm_medium'], ['camp', 'utm_campaign']] as const) {
    const value = tag(query.get(name));
    if (value) parts.push(`${short}=${value}`);
  }
  return parts.join(';');
}

let known: string | null = null;

/** The header value for this tab ('' when there is nothing to say, or outside a browser). */
export function jamArrival(): string {
  if (known !== null) return known;
  if (typeof window === 'undefined') return '';
  try {
    const kept = window.sessionStorage.getItem(KEY);
    if (kept !== null) { known = kept; return known; }
  } catch { /* no storage: this load only */ }
  known = arrivalFrom(document.referrer, window.location.search, window.location.hostname);
  try { window.sessionStorage.setItem(KEY, known); } catch { /* this load only */ }
  return known;
}
