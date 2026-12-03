import { Request, Response } from 'express';
import { OrderService } from '../services/orderService';

// Handles incoming HTTP requests for orders.
export class OrderController {
  constructor(private orderService: OrderService) {}

  async createOrder(req: Request, res: Response) {
    const order = await this.orderService.registerOrder(req.body);
    return res.status(201).json(order);
  }

  // Finance manager approves (or rejects) a pending high-value order.
  async approveOrder(req: Request, res: Response) {
    const { orderId } = req.params;
    const { approved, approverId } = req.body;
    const result = await this.orderService.recordManagerDecision(orderId, approved, approverId);
    return res.status(200).json(result);
  }

  async evaluateApproval(req: Request, res: Response) {
    const { orderId } = req.params;
    const result = await this.orderService.evaluateOrderApproval(orderId, req.body.amount);
    return res.status(200).json(result);
  }

  async cancelOrder(req: Request, res: Response) {
    await this.orderService.cancelOrder(req.params.orderId, req.body.reason ?? 'Cancelled by customer');
    return res.status(204).send();
  }

  async getOrder(req: Request, res: Response) {
    const summary = await this.orderService.getOrderSummary(req.params.orderId);
    return res.json(summary);
  }
}
