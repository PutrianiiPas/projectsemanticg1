import { CourierClient } from '../config/courier';
import { OrderRecord } from '../types/order';

/**
 * Creates shipments with the courier and tracks parcels.
 */
export class ShippingService {
  constructor(private courier: CourierClient) {}

  // Book a courier pickup and return the tracking number.
  public async createShipment(order: OrderRecord): Promise<string> {
    const booking = await this.courier.book({
      reference: order.id,
      address: order.shippingAddress,
      parcels: order.items.map((i) => ({ sku: i.productId, qty: i.quantity })),
    });
    return booking.trackingNumber;
  }

  public async trackShipment(trackingNumber: string) {
    return this.courier.track(trackingNumber);
  }
}
