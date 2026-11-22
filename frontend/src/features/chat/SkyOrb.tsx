/** Animated, CSS-only sky-blue brand orb. Decorative: never replaces an accessible status label. */
export type SkyOrbSize = 'launcher' | 'hero' | 'thinking';

export function SkyOrb({ size = 'hero', thinking = false, shared = false }: {
  size?: SkyOrbSize;
  thinking?: boolean;
  shared?: boolean;
}) {
  return (
    <span
      className={[
        'hpc-sky-orb',
        'hpc-sky-orb--' + size,
        thinking ? 'hpc-sky-orb--active' : '',
        shared ? 'hpc-sky-orb--shared' : '',
      ].filter(Boolean).join(' ')}
      data-orb-mode={thinking ? 'thinking' : 'idle'}
      aria-hidden="true"
    >
      <span className="hpc-sky-orb__water" />
      <span className="hpc-sky-orb__light" />
      <span className="hpc-sky-orb__shine" />
    </span>
  );
}
