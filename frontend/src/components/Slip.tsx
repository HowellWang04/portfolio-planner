/**
 * A slip of the student's own document: where it is, then the words.
 * `marked` highlights the whole text, for an exact quote a highlight cites.
 */
export function Slip({
  path,
  where,
  projectName,
  text,
  marked = false,
}: {
  path: string;
  where: string;
  projectName?: string;
  text: string;
  marked?: boolean;
}) {
  const words = text.replace(/\s*\n\s*/g, ' ');
  return (
    <figure className="slip">
      <figcaption className="src">
        <code>{path}</code>, {where}
        {projectName ? `, ${projectName}` : ''}
      </figcaption>
      <blockquote className="quote">{marked ? <mark>{words}</mark> : words}</blockquote>
    </figure>
  );
}
