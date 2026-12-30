import { redirect } from "next/navigation";

/** The globe with every place began here as a trial. It has a page of its own now. */
export default function ExplorePage() {
  redirect("/globe");
}
