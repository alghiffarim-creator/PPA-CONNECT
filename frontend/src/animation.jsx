import React, {useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore} from 'react';
import gsap from 'gsap';
import Lenis from 'lenis';
import {animate, motion} from 'motion/react';
import {ChevronRight, LoaderCircle} from 'lucide-react';
import 'lenis/dist/lenis.css';

const desktopPointer = '(min-width: 801px) and (pointer: fine) and (hover: hover)';
const reducedMotion = '(prefers-reduced-motion: reduce)';

function subscribeReducedMotion(onChange) {
  const media = window.matchMedia(reducedMotion);
  media.addEventListener('change', onChange);
  return () => media.removeEventListener('change', onChange);
}

// Visual preferences are device-local; no account or session data is touched.
export function useMotionPreference() {
  const [mode, setMode] = useState(() => {
    try { return localStorage.getItem('ppa_motion') === 'off' ? 'off' : 'on'; }
    catch { return 'on'; }
  });
  const reduced = useSyncExternalStore(subscribeReducedMotion, () => window.matchMedia(reducedMotion).matches);
  const enabled = mode === 'on' && !reduced;
  useLayoutEffect(() => {
    document.documentElement.dataset.ppaMotion = enabled ? 'on' : 'off';
    try { localStorage.setItem('ppa_motion', mode); } catch {}
  }, [mode, enabled]);
  return {mode, setMode, enabled, reduced};
}

const tapSpring = {type: 'spring', stiffness: 400, damping: 26, mass: .8};
const expandSpring = {type: 'spring', stiffness: 185, damping: 26, mass: 1};

// Expand the real viewport from the tapped card. Clipping keeps type and avatars
// at their natural size, even when the card is partway down a scrolled page.
function expandFromCard(panel, origin) {
  const bounds = panel.getBoundingClientRect();
  const edges = [
    origin.top - bounds.top, bounds.right - origin.right,
    bounds.bottom - origin.bottom, origin.left - bounds.left,
  ].map(distance => Math.max(0, distance) + 'px');
  const start = `inset(${edges.join(' ')} round ${origin.radius})`;
  panel.style.clipPath = start;
  panel.classList.add('ppa-expanding');
  function reset() {
    panel.style.removeProperty('clip-path');
    panel.classList.remove('ppa-expanding');
  }
  const animation = animate(start, 'inset(0px 0px 0px 0px round 0px)', {
    ...expandSpring,
    onUpdate: value => { panel.style.clipPath = value; },
    onComplete: reset,
  });
  return () => {
    animation.stop();
    reset();
  };
}

export function usePageReveal(view, page, enabled) {
  const cardOrigin = useRef(null);
  useLayoutEffect(() => {
    const origin = cardOrigin.current;
    cardOrigin.current = null;
    if (!enabled || view === 'checking') return;
    const scope = document.getElementById('root');
    if (!scope) return;
    const panel = origin && scope.querySelector('.main > .ppa-animated-page, .main > .chat-layout');
    const stopExpansion = panel && expandFromCard(panel, origin);
    const context = gsap.context(() => {
      const timeline = gsap.timeline({defaults: {ease: 'power3.out'}});
      const reveal = (selector, vars, position) => {
        const nodes = scope.querySelectorAll(selector);
        if (nodes.length) timeline.from(nodes, {
          opacity: .55, y: 16, duration: .5, clearProps: 'opacity,transform', ...vars,
        }, position);
      };
      if (view === 'login') {
        reveal('.login-card', {y: 22, duration: .58}, 0);
        reveal('.login-story > *', {stagger: .06}, .06);
      } else {
        if (panel) {
          const body = panel.querySelector(page === 'directory' ? '.people-grid' : '.ppa-scroll-body');
          timeline.from(body || panel.children, {
            opacity: 0, duration: .32, clearProps: 'opacity',
          }, .1);
        } else {
          const curtain = scope.querySelector('.ppa-page-curtain');
          if (curtain) timeline.fromTo(curtain, {opacity: 1, scaleX: 1}, {
            opacity: 0, scaleX: 0, duration: .55, ease: 'power3.inOut',
          }, 0);
        }
        reveal(page === 'chat' ? '.panel-heading > div, .conversation .conversation-title' : '.section-title > div',
          {duration: .44}, .08);
        if (page === 'home') {
          reveal('.home-hero > div > :is(.home-kicker, h2, p, small)', {stagger: .045}, .13);
          reveal('.home-hero-logo', {scale: .94}, .15);
          reveal('.home-stat .stat-number', {stagger: .04, duration: .36}, .2);
        }
      }
    }, scope);
    return () => {
      stopExpansion?.();
      context.revert();
    };
  }, [view, page, enabled]);

  return button => {
    if (!enabled || !button) return;
    const {top, right, bottom, left} = button.getBoundingClientRect();
    const radius = getComputedStyle(button).borderTopLeftRadius;
    cardOrigin.current = {top, right, bottom, left, radius};
  };
}

export function useSidebarProximity(sidebar, active) {
  useEffect(() => {
    const rail = sidebar.current;
    if (!active || !rail) return;
    const media = window.matchMedia(desktopPointer);
    let closeTimer;
    const close = () => {
      clearTimeout(closeTimer);
      closeTimer = undefined;
      rail.removeAttribute('data-near');
    };
    const move = ({clientX, clientY, pointerType}) => {
      if (!media.matches || pointerType !== 'mouse') return;
      const bounds = rail.getBoundingClientRect();
      if (clientX <= bounds.right + 20 && clientY >= bounds.top && clientY < bounds.bottom) {
        clearTimeout(closeTimer);
        closeTimer = undefined;
        rail.dataset.near = '';
      } else if (rail.hasAttribute('data-near') && closeTimer === undefined) {
        closeTimer = setTimeout(close, 130);
      }
    };
    window.addEventListener('pointermove', move, {passive: true});
    document.documentElement.addEventListener('pointerleave', close);
    window.addEventListener('blur', close);
    media.addEventListener('change', close);
    return () => {
      close();
      window.removeEventListener('pointermove', move);
      document.documentElement.removeEventListener('pointerleave', close);
      window.removeEventListener('blur', close);
      media.removeEventListener('change', close);
    };
  }, [sidebar, active]);
}

export function PointerSpotlight({enabled}) {
  const light = useRef(null);
  useEffect(() => {
    const layer = light.current;
    if (!enabled || !layer) return;
    const surface = layer.parentElement;
    const media = window.matchMedia(desktopPointer);
    let frame = 0, x, y;
    const hide = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      layer.removeAttribute('data-visible');
    };
    const move = ({clientX, clientY, pointerType}) => {
      if (!media.matches || pointerType !== 'mouse') return;
      x = clientX;
      y = clientY;
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const rect = surface.getBoundingClientRect();
        layer.style.setProperty('--spot-x', `${x - rect.left}px`);
        layer.style.setProperty('--spot-y', `${y - rect.top}px`);
        layer.dataset.visible = '';
      });
    };
    surface.addEventListener('pointermove', move, {passive: true});
    surface.addEventListener('pointerleave', hide);
    window.addEventListener('blur', hide);
    media.addEventListener('change', hide);
    return () => {
      hide();
      surface.removeEventListener('pointermove', move);
      surface.removeEventListener('pointerleave', hide);
      window.removeEventListener('blur', hide);
      media.removeEventListener('change', hide);
    };
  }, [enabled]);
  return <div ref={light} className="ppa-spotlight" aria-hidden="true"/>;
}

export function useIncomingMessageReveal(list, rows, scope, ready, enabled, userId) {
  const baseline = useRef(null);
  const running = useRef(new Set());
  useLayoutEffect(() => {
    const animations = running.current;
    return () => {
      animations.forEach(animation => animation.cancel());
      animations.clear();
    };
  }, [scope, ready, enabled]);

  useLayoutEffect(() => {
    if (!ready || !list.current) {
      baseline.current = null;
      return;
    }
    const previous = baseline.current;
    const lastId = rows.reduce((last, row) => Math.max(last, row.id), 0);
    baseline.current = {scope, lastId: Math.max(lastId, previous?.scope === scope ? previous.lastId : 0)};
    if (!enabled || previous?.scope !== scope) return;

    for (const row of rows) {
      if (row.id <= previous.lastId || row.sender_id === userId || row.deleted) continue;
      const bubble = list.current.querySelector(`[data-message-id="${row.id}"] > .bubble`);
      if (!bubble?.animate) continue;
      const animation = bubble.animate([
        {opacity: .48, transform: 'translateY(9px)'},
        {opacity: 1, transform: 'translateY(0)'},
      ], {duration: 360, easing: 'cubic-bezier(.2,.75,.25,1)'});
      const animations = running.current;
      animations.add(animation);
      animation.finished.then(() => animations.delete(animation), () => animations.delete(animation));
    }
  }, [list, rows, scope, ready, enabled, userId]);
}

// Lenis is deliberately scoped to low-complexity content pages, not chat,
// calls, settings, forms with their own scrollers, or the mobile viewport.
const smoothPages = new Set(['home', 'news', 'moments', 'polls', 'directory', 'apps']);
const interactive = 'textarea,input,select,[contenteditable], [role="dialog"], .social-modal, .modal, [data-lenis-prevent]';
export function WorkspacePage({page, enabled, children}) {
  const wrapper = useRef(null), content = useRef(null);
  useEffect(() => {
    if (!enabled || !smoothPages.has(page) || !wrapper.current || !content.current) return;
    const media = window.matchMedia(desktopPointer);
    const scrollArea = wrapper.current;
    let instance;
    const update = () => {
      instance?.destroy();
      instance = undefined;
      if (!media.matches) return;
      try {
        instance = new Lenis({wrapper: scrollArea, content: content.current,
          autoRaf: true, smoothWheel: true, syncTouch: false, lerp: .13,
          infinite: false, allowNestedScroll: true,
          // Async pages can grow before Lenis's debounced resize observer runs.
          virtualScroll: () => {
            if (instance && instance.limit !== scrollArea.scrollHeight - scrollArea.clientHeight) instance.resize();
          },
          prevent: node => node instanceof Element && Boolean(node.closest(interactive))});
      } catch { /* Preserve native scrolling if the optional effect cannot start. */ }
    };
    update();
    media.addEventListener('change', update);
    return () => {media.removeEventListener('change', update);instance?.destroy();};
  }, [page, enabled]);
  return <section ref={wrapper} className="content ppa-animated-page">
    <div ref={content} className="ppa-scroll-body">{children}</div>
  </section>;
}

export function cardMotion(enabled) {
  if (!enabled) return {animate: {y: 0, scale: 1}, transition: {duration: 0}};
  return {
    whileHover: {y: -3},
    whileTap: {y: 0, scale: .96},
    transition: tapSpring,
  };
}

export function EmployeeCount({id, count, enabled, className}) {
  return <motion.span className={className}
    layoutId={enabled ? 'employee-count-' + id : undefined}
    transition={{layout: expandSpring}}>
    {count}
  </motion.span>;
}

export function LoginButton({busy, enabled, tr, actionLabel}) {
  const label = busy ? tr('Sedang masuk…', 'Signing in…') : actionLabel || tr('Masuk', 'Sign in');
  const compact = busy && enabled;
  return <motion.button
    className="primary login-submit" type="submit" disabled={busy}
    aria-label={label} aria-busy={busy} initial={false}
    animate={{width: compact ? 48 : '100%', borderRadius: compact ? 24 : 12}}
    transition={enabled ? {...tapSpring, damping: 34} : {duration: 0}}
    whileTap={enabled && !busy ? {scale: .97} : undefined}>
    {compact ? <motion.span key="spinner" className="login-progress"
      initial={{opacity: 0, scale: .7}} animate={{opacity: 1, scale: 1}}
      transition={{...tapSpring, delay: .06}}>
      <LoaderCircle className="login-spinner" size={23} aria-hidden="true"/>
    </motion.span> :
      <span>{label}{!busy && <ChevronRight size={18} aria-hidden="true"/>}</span>}
  </motion.button>;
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
