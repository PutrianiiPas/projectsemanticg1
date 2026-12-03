import { Database } from '../config/database';
import { OrderRecord, OrderStatus } from '../types/order';

export class OrderRepository {
  constructor(private db: Database) {}

  async findById(orderId: string): Promise<OrderRecord> {
    const query = 'SELECT * FROM orders WHERE id = ?';
    const result = await this.db.execute(query, [orderId]);
    return result.rows[0] as OrderRecord;
  }

  async create(order: Partial<OrderRecord>): Promise<OrderRecord> {
    const result = await this.db.execute(
      'INSERT INTO orders (customer_id, total_amount, status) VALUES (?, ?, ?) RETURNING *',
      [order.customerId, order.totalAmount, order.status],
    );
    return result.rows[0] as OrderRecord;
  }

  async updateStatus(orderId: string, status: OrderStatus): Promise<void> {
    await this.db.execute('UPDATE orders SET status = ? WHERE id = ?', [status, orderId]);
  }

  async updatePaymentStatus(orderId: string, paymentStatus: string): Promise<void> {
    await this.db.execute('UPDATE orders SET payment_status = ? WHERE id = ?', [paymentStatus, orderId]);
  }

  async findPendingApproval(): Promise<OrderRecord[]> {
    const result = await this.db.execute("SELECT * FROM orders WHERE status = 'PENDING_APPROVAL'", []);
    return result.rows as OrderRecord[];
  }
}
