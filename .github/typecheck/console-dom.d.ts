// Types the console's JavaScript needs and tsc cannot infer (#4187, step 2). This file is READ by tsc_gate only; no served
// file includes it, and no served file changes for it.
//
// `document.getElementById(id)` and `document.querySelector(sel)` are typed `HTMLElement | null` / `Element | null` by lib.dom,
// whatever the id or the selector names. The console reads `.value`, `.disabled`, `.files`, `.dataset`, `.focus()` off them
// where the markup fixed the kind, and tsc reported 150+ "Property X does not exist on type Element" findings that were
// never a bug and hid the real ones (e.g. #4307). Typed `any` HERE, once, instead of a cast in 150 places of served code.
// (A cast adds parentheses to the served file; an overload here adds nothing to it.) The price is named: a misspelled
// property of such an element is no longer found by tsc.
interface Document {
  getElementById(elementId: string): any;
  querySelector(selectors: string): any;
}

// #3066: remote-monitor.js publishes `window.RemoteMonitor = { open }` and remote.js (loaded after it in remote.html)
// calls it. lib.dom's Window has no such property; it is named here instead of a cast in the served files.
interface Window {
  RemoteMonitor: { open(opts: any): any };
}

// #4619: rfb-core.js publishes `globalThis.RfbCore` (the RFB client core monitor.js and remote-monitor.js share) and both
// clients read it as a global, the way every classic script of the console reads its neighbours. Named here, once.
declare var RfbCore: any;
