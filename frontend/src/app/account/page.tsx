import type { Metadata } from "next";
import { AccountScreen } from "@/components/product/account/account-screen";

export const metadata: Metadata = {
  title: "Your account · Cardinerary",
  description: "Download your data, change your password or delete your account.",
};

export default function AccountPage() {
  return <AccountScreen />;
}
