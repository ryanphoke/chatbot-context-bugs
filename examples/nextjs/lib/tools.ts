import { tool } from "ai";
import { z } from "zod";

const STATUSES = ["processing", "shipped", "out for delivery", "delivered"] as const;
const LOCATIONS = ["Reno, NV", "Sacramento, CA", "Salt Lake City, UT", "Boise, ID", "Portland, OR"];
const TRACKING = [
  "Shipping label created; carrier awaiting item",
  "Picked up by carrier at origin facility",
  "Arrived at regional sorting facility",
  "Departed regional sorting facility",
  "In transit to destination hub",
  "Arrived at destination hub",
  "Processed through destination hub; assigned to local route",
  "Loaded on delivery vehicle",
];

/** Order lookup with made-up but stable data, so demos and tests are repeatable. */
export const getOrder = tool({
  description: "Look up an order by its number: status, items and estimated delivery date.",
  inputSchema: z.object({ order_id: z.string().describe("The order number, digits only") }),
  execute: async ({ order_id }) => {
    const n = Number.parseInt(order_id, 10);
    if (!Number.isFinite(n)) return { error: `"${order_id}" is not an order number` };
    return {
      order_id,
      status: STATUSES[n % STATUSES.length],
      items: [`Item ${n % 97}`, `Item ${(n * 7) % 97}`],
      estimated_delivery: `2026-12-${String(15 + (n % 10)).padStart(2, "0")}`,
      // Carrier scan history: realistic, and large. Results like this are why old
      // tool output has to be trimmed from later turns (see tool_output_bloat).
      tracking_events: TRACKING.map((event, i) => ({
        at: `2026-12-${String(1 + i).padStart(2, "0")}T${String(8 + ((n + i) % 10)).padStart(2, "0")}:15:00Z`,
        location: LOCATIONS[(n + i) % LOCATIONS.length],
        event,
      })),
    };
  },
});
