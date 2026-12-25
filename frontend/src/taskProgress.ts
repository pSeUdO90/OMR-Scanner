let active = 0;
const listeners = new Set<() => void>();
export const taskProgress = {
  subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
  snapshot: () => active,
  begin() {
    active += 1; listeners.forEach(listener => listener());
    let finished = false;
    return () => {
      if (finished) return;
      finished = true; active = Math.max(0, active - 1);
      listeners.forEach(listener => listener());
    };
  },
};
