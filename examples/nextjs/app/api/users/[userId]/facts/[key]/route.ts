import { setFact } from "@/lib/db";

export const runtime = "nodejs";

type Params = { params: Promise<{ userId: string; key: string }> };

export async function PUT(request: Request, { params }: Params) {
  const { userId, key } = await params;
  const body = await request.json().catch(() => null);
  if (typeof body?.value !== "string") {
    return Response.json({ error: "value must be a string" }, { status: 400 });
  }
  setFact(userId, key, body.value);
  return Response.json({ ok: true });
}
