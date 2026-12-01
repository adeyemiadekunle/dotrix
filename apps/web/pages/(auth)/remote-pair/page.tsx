import { useSearchParams } from "@/lib/navigation";

import { RemotePairConnect } from "./remote-pair-connect";

export default function RemotePairPage() {
  const params = useSearchParams();
  return <RemotePairConnect code={params.get("code") ?? ""} />;
}
