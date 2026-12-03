import { ProductRepository } from '../repositories/productRepository';

/**
 * Product catalogue browsing for the storefront.
 */
export class ProductCatalogService {
  constructor(private products: ProductRepository) {}

  public async searchProducts(keyword: string, page = 1) {
    return this.products.search(keyword, { page, pageSize: 20 });
  }

  public async getProductDetail(productId: string) {
    const product = await this.products.findById(productId);
    return { ...product, priceLabel: `$${product.price.toFixed(2)}` };
  }
}
