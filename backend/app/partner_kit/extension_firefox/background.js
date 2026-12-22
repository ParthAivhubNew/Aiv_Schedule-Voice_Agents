// Firefox build. Same behaviour as the Chrome one: the sidebar opens, and the page is read for this click only.
// Clicking the Outreach button opens the side panel and, in the same click, reads a few facts about the page you are on
// (its address, title, site name, main heading and any text you selected). Chrome allows that for this click and this page only:
// the extension has no standing access to any site. Nothing is read until you click, and nothing leaves your browser from here.
browser.action.onClicked.addListener(async (tab) => {
  browser.sidebarAction.open().catch(() => {});
  let page = null;
  try {
    const [out] = await browser.scripting.executeScript({ target: { tabId: tab.id }, files: ["page_facts.js"] });
    page = out && out.result ? out.result : null;
  } catch (e) { /* a page the browser keeps private (settings, the web store): nothing to read */ }
  await browser.storage.session.set({ page: page ? { ...page, at: Date.now() } : null });
});
