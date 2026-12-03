import { ApprovalResult, ApprovalStatus } from '../types/workflow';
import { OrderRecord, OrderStatus, NewOrderInput } from '../types/order';
import { OrderRepository } from '../repositories/orderRepository';
import { InventoryService } from './inventoryService';
import { PaymentService } from './paymentService';
import { NotificationService } from './notificationService';
import { WorkflowDispatcher } from '../workflow/workflowDispatcher';
import { logger } from '../utils/logger';

// Orders at or above this amount must be approved by a senior finance manager.
export const HIGH_VALUE_ORDER_THRESHOLD = 10000;

/**
 * Business logic for the order lifecycle: registration, approval,
 * fulfillment hand-off and cancellation.
 */
export class OrderService {
  constructor(
    private repo: OrderRepository,
    private inventory: InventoryService,
    private payments: PaymentService,
    private notifications: NotificationService,
    private dispatchEngine: WorkflowDispatcher,
  ) {}

  // Register a new customer order and start the order process.
  public async registerOrder(input: NewOrderInput): Promise<OrderRecord> {
    const totalAmount = input.items.reduce((sum, item) => sum + item.unitPrice * item.quantity, 0);
    const order = await this.repo.create({
      customerId: input.customerId,
      items: input.items,
      totalAmount,
      status: OrderStatus.RECEIVED,
    });
    logger.info(`Order ${order.id} registered for customer ${input.customerId}`);
    await this.dispatchEngine.triggerWorkflowEvent(order.id, 'ORDER_RECEIVED');
    return order;
  }

  // Order validation against workflow thresholds (high-value orders need manual approval).
  public async evaluateOrderApproval(orderId: string, amount: number): Promise<ApprovalResult> {
    const order = await this.repo.findById(orderId);
    if (order.totalAmount >= HIGH_VALUE_ORDER_THRESHOLD) {
      await this.repo.updateStatus(orderId, OrderStatus.PENDING_APPROVAL);
      return { status: ApprovalStatus.PENDING_SENIOR_REVIEW, threshold: HIGH_VALUE_ORDER_THRESHOLD };
    }
    return this.proceedToFulfillment(order);
  }

  // Called when a finance manager approves or rejects a high-value order.
  public async recordManagerDecision(orderId: string, approved: boolean, approverId: string): Promise<ApprovalResult> {
    const order = await this.repo.findById(orderId);
    if (!approved) {
      await this.repo.updateStatus(orderId, OrderStatus.REJECTED);
      await this.notifications.sendOrderRejected(order);
      return { status: ApprovalStatus.REJECTED, approverId };
    }
    logger.info(`High-value order ${orderId} approved by ${approverId}`);
    return this.proceedToFulfillment(order);
  }

  private async proceedToFulfillment(order: OrderRecord): Promise<ApprovalResult> {
    await this.repo.updateStatus(order.id, OrderStatus.APPROVED);
    await this.dispatchEngine.triggerWorkflowEvent(order.id, 'ORDER_APPROVED');
    return { status: ApprovalStatus.APPROVED, timestamp: Date.now() };
  }

  // Cancel an order and release any reserved stock and payment holds.
  public async cancelOrder(orderId: string, reason: string): Promise<void> {
    const order = await this.repo.findById(orderId);
    await this.inventory.releaseStock(order.items);
    await this.payments.voidAuthorization(order.paymentId);
    await this.repo.updateStatus(orderId, OrderStatus.CANCELLED);
    await this.notifications.sendOrderCancelled(order, reason);
  }

  public async getOrderSummary(orderId: string) {
    const order = await this.repo.findById(orderId);
    return {
      id: order.id,
      status: order.status,
      itemCount: order.items.length,
      totalAmount: order.totalAmount,
    };
  }
}
