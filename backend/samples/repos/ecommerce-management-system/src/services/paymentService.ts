import { PaymentGatewayClient } from '../config/paymentGateway';
import { OrderRecord } from '../types/order';
import { logger } from '../utils/logger';

export interface AuthorizationResult {
  authorized: boolean;
  authorizationCode?: string;
  declineReason?: string;
}

/**
 * Handles card payments through the external payment gateway:
 * authorization holds, capture, void and refunds.
 */
export class PaymentService {
  constructor(private gateway: PaymentGatewayClient) {}

  // Place an authorization hold on the customer's card for the order total.
  public async authorizePayment(order: OrderRecord): Promise<AuthorizationResult> {
    const response = await this.gateway.authorize({
      amount: order.totalAmount,
      currency: 'USD',
      reference: order.id,
      cardToken: order.paymentToken,
    });
    if (!response.approved) {
      logger.warn(`Payment authorization declined for order ${order.id}: ${response.reason}`);
      return { authorized: false, declineReason: response.reason };
    }
    return { authorized: true, authorizationCode: response.code };
  }

  // Check that an existing authorization is still valid before capturing funds.
  public async isAuthorizationValid(authorizationCode: string): Promise<boolean> {
    const status = await this.gateway.getAuthorizationStatus(authorizationCode);
    return status === 'ACTIVE';
  }

  public async capturePayment(order: OrderRecord, authorizationCode: string): Promise<void> {
    await this.gateway.capture(authorizationCode, order.totalAmount);
    logger.info(`Captured payment for order ${order.id}`);
  }

  public async voidAuthorization(paymentId: string): Promise<void> {
    await this.gateway.void(paymentId);
  }

  // Refund a captured payment, fully or partially.
  public async refundPayment(order: OrderRecord, amount?: number): Promise<void> {
    await this.gateway.refund(order.paymentId, amount ?? order.totalAmount);
  }
}
