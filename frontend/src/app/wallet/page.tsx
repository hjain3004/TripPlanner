import type { Metadata } from "next";

import { AppFrame } from "@/components/product/app-frame";
import { PageCover } from "@/components/product/city-cover";
import { WalletPanel } from "@/components/product/wallet/wallet-panel";

export const metadata: Metadata = {
  title: "Your wallet · Cardinerary",
  description:
    "The cards and points balances saved to your account, and what planning will use.",
};

export default function WalletPage() {
  return (
    <AppFrame cover={<PageCover plain="bridge" title="Your wallet" intro="Every plan uses the cards and points you save here." />}>
      <WalletPanel />
    </AppFrame>
  );
}
