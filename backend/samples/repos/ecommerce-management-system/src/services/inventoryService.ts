import { ProductRepository } from '../repositories/productRepository';
import { OrderItem } from '../types/order';

/**
 * Warehouse stock management: availability checks and reservations.
 */
export class InventoryService {
  constructor(private products: ProductRepository) {}

  // Check stock availability for every item of an order.
  public async checkStockAvailability(items: OrderItem[]): Promise<{ available: boolean; missing: string[] }> {
    const missing: string[] = [];
    for (const item of items) {
      const stock = await this.products.getStockLevel(item.productId);
      if (stock < item.quantity) {
        missing.push(item.productId);
      }
    }
    return { available: missing.length === 0, missing };
  }

  public async reserveStock(items: OrderItem[]): Promise<void> {
    for (const item of items) {
      await this.products.decrementStock(item.productId, item.quantity);
    }
  }

  public async releaseStock(items: OrderItem[]): Promise<void> {
    for (const item of items) {
      await this.products.incrementStock(item.productId, item.quantity);
    }
  }

  // Estimated restock date reported by the supplier, used for backorders.
  public async getRestockDate(productId: string): Promise<Date | null> {
    return this.products.getExpectedRestockDate(productId);
  }
}
