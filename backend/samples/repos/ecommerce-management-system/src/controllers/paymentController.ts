import { Request, Response } from 'express';
import { PaymentService } from '../services/paymentService';
import { OrderRepository } from '../repositories/orderRepository';

export class PaymentController {
  constructor(private payments: PaymentService, private orders: OrderRepository) {}

  // Gateway webhook: payment authorization status changed.
  async handleAuthorizationWebhook(req: Request, res: Response) {
    const { reference, status } = req.body;
    await this.orders.updatePaymentStatus(reference, status);
    return res.sendStatus(200);
  }

  async refund(req: Request, res: Response) {
    const order = await this.orders.findById(req.params.orderId);
    await this.payments.refundPayment(order, req.body.amount);
    return res.sendStatus(202);
  }
}
