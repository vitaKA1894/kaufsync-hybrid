import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  computeVisualViewportMetrics,
  resetViewportScrollOffset,
  scrollChildIntoContainer
} from './viewportScroll.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '..', '..');
const srcDir = path.resolve(__dirname, '..');

console.log('Testing iOS Safari Standalone PWA viewport, safe-area & input focus stability fixes...');

// 1. VisualViewport keyboard detection (iOS overlay keyboard vs Android resizes-content)
{
  // iOS Safari keyboard open with offsetTop = 0
  const iosOpen = computeVisualViewportMetrics({
    innerHeight: 852,
    visualViewport: { height: 516, offsetTop: 0 }
  });
  assert.strictEqual(iosOpen.isKeyboardOpen, true);
  assert.strictEqual(iosOpen.viewportHeight, 516);
  assert.strictEqual(iosOpen.keyboardBottomInset, 336);

  // iOS Safari keyboard open even when WebKit panned visualViewport.offsetTop > 0
  const iosPanned = computeVisualViewportMetrics({
    innerHeight: 852,
    visualViewport: { height: 516, offsetTop: 260 }
  });
  assert.strictEqual(iosPanned.isKeyboardOpen, true, 'isKeyboardOpen must remain true when vv.offsetTop > 0');
  assert.strictEqual(iosPanned.keyboardBottomInset, 76);
  assert.strictEqual(iosPanned.offsetTop, 260);

  // Android WebView (window.innerHeight shrinks alongside visualViewport)
  const androidResized = computeVisualViewportMetrics({
    innerHeight: 480,
    visualViewport: { height: 480, offsetTop: 0 }
  });
  assert.strictEqual(androidResized.isKeyboardOpen, false);
  assert.strictEqual(androidResized.keyboardBottomInset, 0);
}

// 2. resetViewportScrollOffset restores accidental root scroll without errors
{
  let scrollCalls = 0;
  const mockWin = {
    scrollY: 140,
    scrollX: 0,
    scrollTo(x, y) {
      scrollCalls += 1;
      this.scrollX = x;
      this.scrollY = y;
    }
  };
  const mockDoc = {
    documentElement: { scrollTop: 140, scrollLeft: 5 },
    body: { scrollTop: 140, scrollLeft: 0 }
  };
  resetViewportScrollOffset(mockWin, mockDoc);
  assert.strictEqual(mockDoc.documentElement.scrollTop, 0);
  assert.strictEqual(mockDoc.documentElement.scrollLeft, 0);
  assert.strictEqual(mockDoc.body.scrollTop, 0);
  assert.strictEqual(mockWin.scrollY, 0);
  assert.strictEqual(scrollCalls, 1);

  // Already at (0, 0) -> does not trigger redundant scrollTo
  resetViewportScrollOffset(mockWin, mockDoc);
  assert.strictEqual(scrollCalls, 1);
}

// 3. scrollChildIntoContainer scrolls dedicated inner container instead of outer window
{
  let scrolledArgs = null;
  let globalScrollCalled = false;
  const container = {
    scrollTop: 0,
    clientHeight: 300,
    getBoundingClientRect: () => ({ top: 100 }),
    scrollTo: (opts) => {
      scrolledArgs = opts;
    }
  };
  const target = {
    closest: (sel) => (sel === '.streamlined-scroll-body' ? container : null),
    getBoundingClientRect: () => ({ top: 360, height: 44 }),
    scrollIntoView: () => {
      globalScrollCalled = true;
    }
  };
  scrollChildIntoContainer(target, '.streamlined-scroll-body');
  assert.strictEqual(globalScrollCalled, false, 'Must scroll container directly, never fallback scrollIntoView');
  assert.ok(scrolledArgs && scrolledArgs.top > 0, 'Inner container scrollTo top must advance to reveal target');
}

// 4. index.html iOS Standalone PWA meta tags
{
  const indexHtml = fs.readFileSync(path.join(frontendDir, 'index.html'), 'utf-8');
  assert.ok(indexHtml.includes('viewport-fit=cover'), 'index.html must include viewport-fit=cover');
  assert.ok(indexHtml.includes('name="apple-mobile-web-app-capable" content="yes"'));
  assert.ok(indexHtml.includes('name="mobile-web-app-capable" content="yes"'));
  assert.ok(indexHtml.includes('name="apple-mobile-web-app-status-bar-style" content="black-translucent"'));
  assert.ok(indexHtml.includes('name="theme-color" content="#0a0f1a"'));
}

// 5. No 100svh or bare 100vh without 100dvh in src styles; root scroll locked while .app-shell scrolls
{
  const styleCss = fs.readFileSync(path.join(srcDir, 'style.css'), 'utf-8');
  const appVue = fs.readFileSync(path.join(srcDir, 'App.vue'), 'utf-8');

  assert.ok(!styleCss.includes('100svh'), 'style.css must not use 100svh');
  assert.ok(!appVue.includes('100svh'), 'App.vue must not use 100svh');
  assert.ok(!appVue.includes('bg-slate-900'), 'App.vue .app-shell must let #0a0f1a background flow behind status bar');
  assert.ok(styleCss.includes('position: fixed;') && styleCss.includes('overflow: hidden;'), 'Root html/body must lock scroll');
  assert.ok(styleCss.includes('user-select: text !important;') && styleCss.includes('-webkit-user-select: text !important;'));
  assert.ok(styleCss.includes('calc(env(safe-area-inset-top, 0px) + 12px)'), 'Topbar must provide comfortable top safe-area inset');
  assert.ok(styleCss.includes('font-size: max(16px, 1em);'), 'Mobile guardrail must enforce >=16px input font-size');

  // Verify no remaining 100vh or 100svh in any .vue or .css file
  const checkFiles = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        checkFiles(full);
      } else if (entry.name.endsWith('.vue') || entry.name.endsWith('.css')) {
        const text = fs.readFileSync(full, 'utf-8');
        assert.ok(!/100svh/.test(text), `${entry.name} must not contain 100svh`);
        assert.ok(!/100vh\b/.test(text), `${entry.name} must use 100dvh instead of bare 100vh`);
        assert.ok(!/\.blur\(/.test(text), `${entry.name} must never call programmatic .blur()`);
      }
    }
  };
  checkFiles(srcDir);
}

// 6. AddItemModal stability: input never remounted on query change, height matches visible viewport, no vv.scroll thrash
{
  const addModal = fs.readFileSync(path.join(srcDir, 'components', 'AddItemModal.vue'), 'utf-8');
  const styleCss = fs.readFileSync(path.join(srcDir, 'style.css'), 'utf-8');
  const inputMatch = addModal.match(/<input[\s\S]*?ref="inputRef"[\s\S]*?\/>/);
  assert.ok(inputMatch, 'AddItemModal must contain search inputRef');
  assert.ok(!/:key=/.test(inputMatch[0]), 'Search input must never carry a dynamic :key');
  assert.ok(addModal.includes('<Teleport to="body">'), 'AddItemModal overlay must teleport directly to body outside scroll tree');
  assert.ok(
    /import\s*\{[^}]*\bnormalizeSearchText\b[^}]*\}\s*from\s*['"]\.\.\/utils\/search['"]/.test(addModal),
    'AddItemModal must import normalizeSearchText used by hasStrongDirectMatches (prevents ReferenceError crash & overlay remount on 1st char)'
  );
  assert.ok(!/window\.visualViewport\.addEventListener\(['"]scroll['"]/.test(addModal), 'AddItemModal must not thrash layout on vv.scroll');
  assert.ok(!addModal.includes('calc(100dvh - max(52px'), 'Rapid-add sheet height must track parent backdrop height (100% / vvHeight), never fixed 100dvh');
  assert.ok(addModal.includes('backdrop-filter: none;'), 'Rapid-add overlay must not trigger WebKit backdrop-filter teardown on typing');
  assert.ok(styleCss.includes('.modal-content.is-rapid-add'), 'Global Glass rules must keep .is-rapid-add solid without backdrop-filter');
  assert.ok(!/\.details-note-input\s*\{[^}]*font-size:\s*14px/.test(addModal), '.details-note-input must be >=16px');
  assert.ok(!/\.custom-note-input\s*\{[^}]*font-size:\s*14px/.test(addModal), '.custom-note-input must be >=16px');
}

// 7. CostBreakdownSheet & other input components maintain >=16px font-size and safe-area hygiene
{
  const cbSheet = fs.readFileSync(path.join(srcDir, 'components', 'CostBreakdownSheet.vue'), 'utf-8');
  assert.ok(!/\.cb-inline-input\s*\{[^}]*font-size:\s*15px/.test(cbSheet), '.cb-inline-input must be >=16px');
  assert.ok(!/window\.visualViewport\.addEventListener\(['"]scroll['"]/.test(cbSheet), 'CostBreakdownSheet must not thrash layout on vv.scroll');

  const listView = fs.readFileSync(path.join(srcDir, 'views', 'ListView.vue'), 'utf-8');
  assert.ok(listView.includes('.list-scroll-area {'), 'ListView must flex-align scroll area for balanced empty state');
  assert.ok(listView.includes('justify-content: center;'), 'Empty state must center vertically');
}

console.log('All iOS Safari Standalone PWA viewport, safe-area & focus stability checks passed!');
