import { Database } from '../config/database';

export class ProductRepository {
  constructor(private db: Database) {}

  async findById(productId: string) {
    const result = await this.db.execute('SELECT * FROM products WHERE id = ?', [productId]);
    return result.rows[0];
  }

  async search(keyword: string, opts: { page: number; pageSize: number }) {
    const offset = (opts.page - 1) * opts.pageSize;
    const result = await this.db.execute(
      'SELECT * FROM products WHERE name LIKE ? LIMIT ? OFFSET ?',
      [`%${keyword}%`, opts.pageSize, offset],
    );
    return result.rows;
  }

  async getStockLevel(productId: string): Promise<number> {
    const result = await this.db.execute('SELECT stock FROM products WHERE id = ?', [productId]);
    return result.rows[0]?.stock ?? 0;
  }

  async decrementStock(productId: string, qty: number) {
    await this.db.execute('UPDATE products SET stock = stock - ? WHERE id = ?', [qty, productId]);
  }

  async incrementStock(productId: string, qty: number) {
    await this.db.execute('UPDATE products SET stock = stock + ? WHERE id = ?', [qty, productId]);
  }

  async getExpectedRestockDate(productId: string): Promise<Date | null> {
    const result = await this.db.execute('SELECT restock_date FROM products WHERE id = ?', [productId]);
    return result.rows[0]?.restock_date ?? null;
  }
}
