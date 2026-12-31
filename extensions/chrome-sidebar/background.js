// A resumed service worker must not accept work left over from an earlier lifetime.
void chrome.storage.session.set({captureWorkerGeneration:crypto.randomUUID()});

chrome.runtime.onInstalled.addListener(() => {
  if (chrome.sidePanel && chrome.sidePanel.setPanelBehavior) {
    chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
  }
});
