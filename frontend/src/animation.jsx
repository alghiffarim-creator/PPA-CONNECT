import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import gsap from 'gsap';
import Lenis from 'lenis';
import {motion, useReducedMotion} from 'motion/react';
import 'lenis/dist/lenis.css';

// Visual preferences are device-local; no account or session data is touched.
export function useMotionPreference() {
  const [mode, setMode] = useState(() => {
    try { return localStorage.getItem('ppa_motion') === 'off' ? 'off' : 'on'; }
    catch { return 'on'; }
  });
  const reduced = useReducedMotion();
  const enabled = mode === 'on' && !reduced;
  useLayoutEffect(() => {
    document.documentElement.dataset.ppaMotion = enabled ? 'on' : 'off';
    try { localStorage.setItem('ppa_motion', mode); } catch {}
  }, [mode, enabled]);
  return {mode, setMode, enabled, reduced};
}

// Scoped GSAP timelines: once per navigation, not on every real-time refresh.
export function usePageReveal(view, page, enabled) {
  useLayoutEffect(() => {
    if (!enabled || view === 'checking') return;
    const scope = document.getElementById('root');
    if (!scope) return;
    const context = gsap.context(() => {
      const reveal = (targets, vars, position) => {
        const nodes = scope.querySelectorAll(targets);
        if (nodes.length) timeline.from(nodes, {opacity: .72, y: 9, duration: .38,
          ease: 'power2.out', clearProps: 'opacity,transform', ...vars}, position);
      };
      const timeline = gsap.timeline();
      if (view === 'login') {
        reveal('.login-card', {y: 12, duration: .45}, 0);
        reveal('.login-story > .story-brand, .login-story > h1, .login-story > p, .login-story > .story-features', {stagger: .055}, .04);
      } else if (page === 'home') {
        reveal('.home-hero > div > .home-kicker, .home-hero > div > h2, .home-hero > div > p, .home-hero > div > small', {stagger: .045}, 0);
        reveal('.home-hero-logo', {y: 7, scale: .96, duration: .42}, .02);
        reveal('.home-stat .stat-number', {stagger: .045, duration: .32}, .1);
      } else {
        reveal('.section-title > div', {y: 5, duration: .25}, 0);
      }
    }, scope);
    return () => context.revert();
  }, [view, page, enabled]);
}

// Lenis is deliberately scoped to low-complexity content pages, not chat,
// calls, settings, forms with their own scrollers, or the mobile viewport.
const smoothPages = new Set(['home', 'news', 'moments', 'polls', 'directory', 'apps']);
const interactive = 'textarea,input,select,[contenteditable], [role="dialog"], .social-modal, .modal, [data-lenis-prevent]';
export function WorkspacePage({page, enabled, children}) {
  const wrapper = useRef(null), content = useRef(null);
  useEffect(() => {
    if (!enabled || !smoothPages.has(page) || !wrapper.current || !content.current) return;
    const media = window.matchMedia('(min-width: 801px) and (pointer: fine) and (hover: hover)');
    let instance;
    const update = () => {
      instance?.destroy();
      instance = undefined;
      if (!media.matches) return;
      try {
        instance = new Lenis({wrapper: wrapper.current, content: content.current,
          autoRaf: true, smoothWheel: true, syncTouch: false, lerp: .13,
          infinite: false, allowNestedScroll: true,
          prevent: node => node instanceof Element && Boolean(node.closest(interactive))});
      } catch { /* Preserve native scrolling if the optional effect cannot start. */ }
    };
    update();
    media.addEventListener('change', update);
    return () => {media.removeEventListener('change', update);instance?.destroy();};
  }, [page, enabled]);
  return <motion.section ref={wrapper} className="content ppa-animated-page"
    initial={enabled ? {opacity: .72} : false} animate={{opacity: 1}}
    transition={{duration: enabled ? .23 : 0, ease: 'easeOut'}}>
    <div ref={content} className="ppa-scroll-body">{children}</div>
  </motion.section>;
}

export function cardMotion(enabled) {
  return enabled ? {whileHover: {y: -3}, whileTap: {scale: .98},
    transition: {type: 'spring', stiffness: 420, damping: 32, mass: .65}} : {};
}

export function MotionSettings({mode, setMode, reduced, tr}) {
  return <div className="ppa-motion-settings">
    <div><h3>{tr('Animasi tampilan','Interface motion')}</h3>
      <p>{tr('Transisi halus, efek kartu dan smooth scroll desktop. Chat dan sentuhan HP tetap menggunakan scroll biasa.','Smooth transitions, card effects and desktop scrolling. Chat and mobile touch keep native scrolling.')}</p>
      {reduced && <small>{tr('Pengaturan kurangi gerakan perangkat sedang aktif.','Your device reduced-motion preference is active.')}</small>}
    </div>
    <button type="button" role="switch" aria-checked={mode === 'on'}
      aria-label={tr('Aktifkan animasi','Enable animation')}
      className={'ppa-motion-switch '+(mode === 'on' ? 'is-on' : '')}
      onClick={() => setMode(mode === 'on' ? 'off' : 'on')}>
      <span className="ppa-motion-thumb" aria-hidden="true"/>
      <span>{mode === 'on' ? tr('Aktif','On') : tr('Nonaktif','Off')}</span>
    </button>
  </div>;
}
