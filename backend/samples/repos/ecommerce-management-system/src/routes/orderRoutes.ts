import { Router } from 'express';
import { OrderController } from '../controllers/orderController';
import { requireRole } from '../middleware/auth';
import { container } from '../config/container';

const router = Router();
const controller = container.resolve(OrderController);

router.post('/orders', (req, res) => controller.createOrder(req, res));

router.get('/orders/:orderId', (req, res) => controller.getOrder(req, res));

// Only senior finance managers may approve high-value orders.
router.post('/orders/:orderId/approve', requireRole('FINANCE_MANAGER'), (req, res) => {
  return controller.approveOrder(req, res);
});

router.post('/orders/:orderId/cancel', (req, res) => {
  return controller.cancelOrder(req, res);
});

export default router;
