"use strict";
// #2475: the page table. Its `render:`/`load:` values are read when this file runs, so it is the LAST of the console.js parts (every function it names is declared by then).
const pages = {
  settings: { crumb: "הגדרות", title: "הגדרות", tabs: [], render: settings, load: loadSettingsData, own: true },   // ‏#954 גל 6
  // ‏#954 גל 7: כותרת אובייקט + datagrid (UI.*, כמו drivers.js) — שרתים/העברות/קבוצות.
  branches: { crumb: "שרתי משנה", title: "שרתי משנה", tabs: ["שרתים", "קבוצות"], render: (i) => branchesPage(i), load: () => loadBranchesData(), own: true },
  // ‏#954: הדף מצייר את הכותרת והלשוניות שלו (own) לפי שפת העיצוב החדשה; הלשוניות בפועל לפי תפקיד (homeTabs).
  home: { crumb: "סקירה כללית", title: "סקירה כללית", tabs: ["סיכום", "משימות", "אירועים"], render: home, load: loadHome, own: true },
  images: { crumb: "אימג'ים", title: "ספריית אימג'ים", tabs: imagesTabs(), render: images, load: loadImages, own: true },
  deploy: { crumb: "סבב הפצה", title: "סבב הפצה", tabs: deployTabs(), render: deploy, load: loadDeploy, own: true },
  asks: { crumb: "שאלות המוח", title: "שאלות המוח", tabs: ["פתוחות", "היסטוריה"], render: (i) => brainAsksPage(i), load: () => loadBrainAsks(), own: true },   // ‏#3654: brain_asks_page.js (נטען אחרי הקובץ הזה); שרת משנה מחוץ להיקף
  machines: { crumb: "מחשבים", title: "מחשבים", tabs: ["כל המחשבים", "נראו ברשת", "דיסקים אדומים"], render: machines, load: loadMachines, own: true },
  health: { crumb: "בריאות ושירותים", title: "בריאות ושירותים", tabs: [], render: health, load: loadHealth, own: true },   // ‏#954 גל 5: בלי לשוניות — בדיקות + עדכון
  // ‏#954 גל 8: רשת כאובייקט — תרשים · חיבורים פיזיים · רשת הפצה · פורטים (=pages.ports). deploy: לא מוצג (pageAllowed).
  network: { crumb: "רשת", title: "רשת", get tabs() { return netTabs(); }, render: (i) => networkPage(i), load: loadNetwork, own: true },
  account: { crumb: "החשבון שלי", title: "החשבון שלי", tabs: [], render: account, load: async () => {}, own: true },
  permissions: { crumb: "משתמשים והרשאות", title: "משתמשים והרשאות", tabs: [], render: permissions, load: loadUsersData, own: true },   // ‏#954 גל 6: טבלה אחת + מטריצה
  logs: { crumb: "יומן", title: "יומן", tabs: [], render: logs, load: loadJournalData, own: true },   // ‏#954 גל 6: יומן אחד עם סינון בדף
  monitor: { crumb: "מוניטור", title: "מוניטור", tabs: [], render: monitorPage, load: loadMonitor, own: true },   // ‏#954 גל 6: הרשימה כטבלה
  drivers: { crumb: "דרייברים", title: "דרייברים", tabs: ["דגמים", "חבילות", "כיסוי לפי מכונה"], render: (i) => driversPage(i), load: () => loadDrivers(), own: true },   // ‏#954 גל 6; lazily: drivers.js loads after this file
  tools: { crumb: "ארגז כלים", title: "ארגז כלים", tabs: [], render: toolsPage, load: loadTools, own: true },   // ‏#649 שלב 1: קבוצה = כרטיס, ☐ בנייה/שיכפול | ☐ תלמיד
  disks: { crumb: "דיסקים", title: "דיסקים", tabs: [], render: () => disksPage(), load: () => loadDisks(), own: true },   // ‏#1857: דיסקים וסטים (disks.js, נטען אחרי הקובץ הזה)
  storage: { crumb: "אחסון", title: "אחסון", tabs: [], render: () => storagePage(), load: () => loadStorage(), own: true },   // ‏#1066 שלב ב': מיקומי הספרייה (storage.js, נטען אחרי הקובץ הזה)
  usbstick: { crumb: "דיסק-און-קי", title: "דיסק-און-קי", tabs: [], render: () => usbStickPage(), load: () => loadUsbStick(), own: true },   // ‏#1920 (usbstick.js, נטען אחרי הקובץ הזה)
  ports: { crumb: "שירותים", title: "שירותים", tabs: [], render: () => servicesPage(), load: () => loadServices(), own: true },   // ‏#3887: דף "שירותים" (console-services.js); המזהה נשאר ports
};
