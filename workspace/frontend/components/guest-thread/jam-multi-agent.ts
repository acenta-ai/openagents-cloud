/**
 * A jam has one agent. Bringing further agents in (the owner's "Add an agent", a guest's
 * "Bring your agent", the sharing switch for it and the Agent tab) is off since 2026-12-30:
 * several agents in one jam was more than a jam needs. The dialogs and the API are kept.
 * A jam that already has several agents keeps its Agent tab, so its owner can still remove one.
 */
export const JAM_MULTI_AGENT = false;
