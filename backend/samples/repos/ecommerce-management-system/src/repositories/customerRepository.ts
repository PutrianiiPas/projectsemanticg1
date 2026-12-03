import { Database } from '../config/database';

export class CustomerRepository {
  constructor(private db: Database) {}

  async findById(customerId: string) {
    const result = await this.db.execute('SELECT * FROM customers WHERE id = ?', [customerId]);
    return result.rows[0];
  }

  async findByEmail(email: string) {
    const result = await this.db.execute('SELECT * FROM customers WHERE email = ?', [email]);
    return result.rows[0] ?? null;
  }
}
