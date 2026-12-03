import { EmailClient } from '../config/email';
import { OrderRecord } from '../types/order';
import { CustomerRepository } from '../repositories/customerRepository';

/**
 * Sends transactional e-mails to customers about their orders.
 */
export class NotificationService {
  constructor(private email: EmailClient, private customers: CustomerRepository) {}

  private async sendEmail(customerId: string, subject: string, body: string): Promise<void> {
    const customer = await this.customers.findById(customerId);
    await this.email.send({ to: customer.email, subject, html: body });
  }

  // Send the order confirmation e-mail after the order has been approved.
  public async sendOrderConfirmation(order: OrderRecord): Promise<void> {
    await this.sendEmail(
      order.customerId,
      `Your order ${order.id} is confirmed`,
      `<p>Thank you! We are preparing ${order.items.length} item(s) for shipment.</p>`,
    );
  }

  public async sendShippingUpdate(order: OrderRecord, trackingNumber: string): Promise<void> {
    await this.sendEmail(
      order.customerId,
      `Order ${order.id} has shipped`,
      `<p>Your tracking number is ${trackingNumber}.</p>`,
    );
  }

  public async sendOrderCancelled(order: OrderRecord, reason: string): Promise<void> {
    await this.sendEmail(order.customerId, `Order ${order.id} cancelled`, `<p>Reason: ${reason}</p>`);
  }

  public async sendOrderRejected(order: OrderRecord): Promise<void> {
    await this.sendEmail(
      order.customerId,
      `Order ${order.id} could not be approved`,
      '<p>Please contact our support team for details.</p>',
    );
  }
}
