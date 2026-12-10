import Link from "next/link";

export default function NotFound() {
  return (
    <div className="message">
      <h1>No such claim or page</h1>
      <p>Check the claim ID, or find the claim on the pipeline.</p>
      <Link href="/" className="button">Open the pipeline</Link>
    </div>
  );
}
