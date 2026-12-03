import { ExternalTaskClient } from '../config/camunda';
import { OrderRepository } from '../repositories/orderRepository';
import { InventoryService } from '../services/inventoryService';
import { PaymentService } from '../services/paymentService';
import { ShippingService } from '../services/shippingService';
import { NotificationService } from '../services/notificationService';
import { InvoiceService } from '../services/invoiceService';

/**
 * Connects BPMN service tasks (external task topics) to application services.
 */
export class WorkflowDispatcher {
  constructor(
    private client: ExternalTaskClient,
    private orders: OrderRepository,
    private inventory: InventoryService,
    private payments: PaymentService,
    private shipping: ShippingService,
    private notifications: NotificationService,
    private invoices: InvoiceService,
  ) {}

  public async triggerWorkflowEvent(orderId: string, eventName: string): Promise<void> {
    await this.client.correlateMessage(eventName, { businessKey: orderId });
  }

  public registerWorkers(): void {
    // Service task "Check Stock Availability"
    this.client.subscribe('check-stock', async ({ task, complete }) => {
      const order = await this.orders.findById(task.businessKey);
      const result = await this.inventory.checkStockAvailability(order.items);
      await complete({ stockAvailable: result.available });
    });

    // Service task "Authorize Payment"
    this.client.subscribe('authorize-payment', async ({ task, complete }) => {
      const order = await this.orders.findById(task.businessKey);
      const auth = await this.payments.authorizePayment(order);
      await complete({ paymentAuthorized: auth.authorized, amount: order.totalAmount });
    });

    // Service task "Ship Order"
    this.client.subscribe('create-shipment', async ({ task, complete }) => {
      const order = await this.orders.findById(task.businessKey);
      const trackingNumber = await this.shipping.createShipment(order);
      await this.notifications.sendShippingUpdate(order, trackingNumber);
      await complete({ trackingNumber });
    });

    // Send task "Send Order Confirmation"
    this.client.subscribe('send-confirmation', async ({ task, complete }) => {
      const order = await this.orders.findById(task.businessKey);
      await this.notifications.sendOrderConfirmation(order);
      await complete();
    });

    // Manual task "Print Paper Invoice"
    this.client.subscribe('print-invoice', async ({ task, complete }) => {
      const order = await this.orders.findById(task.businessKey);
      await this.invoices.printPaperInvoice(order);
      await complete();
    });
  }
}
