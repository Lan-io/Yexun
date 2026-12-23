/** Risk level tag. The level always comes from the report; nothing here works one out. */
export function Severity({ level }: { level: string }) {
  return (
    <span className="sev" data-level={level}>
      {level}
    </span>
  );
}
