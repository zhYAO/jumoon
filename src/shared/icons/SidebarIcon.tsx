type SidebarIconName = 'briefcase' | 'collapse' | 'expand';

export function SidebarIcon({ name }: { name: SidebarIconName }) {
  return (
    <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      {name === 'briefcase' ? (
        <>
          <rect x="2" y="7" width="20" height="15" rx="2" />
          <path d="M8 7V4.5A1.5 1.5 0 0 1 9.5 3h5A1.5 1.5 0 0 1 16 4.5V7M2 13h20" />
        </>
      ) : (
        <>
          <rect x="2" y="4" width="20" height="16" rx="2" />
          <path d="M8 4v16" />
          <path d={name === 'collapse' ? 'm16 8-4 4 4 4' : 'm13 8 4 4-4 4'} />
        </>
      )}
    </svg>
  );
}
