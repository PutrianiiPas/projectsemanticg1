import * as crypto from 'crypto';
import { CustomerRepository } from '../repositories/customerRepository';

/**
 * Customer login and password handling.
 */
export class AuthService {
  constructor(private customers: CustomerRepository) {}

  public hashPassword(password: string, salt: string): string {
    return crypto.pbkdf2Sync(password, salt, 100000, 64, 'sha512').toString('hex');
  }

  public async login(email: string, password: string): Promise<string | null> {
    const customer = await this.customers.findByEmail(email);
    if (!customer) return null;
    const hash = this.hashPassword(password, customer.salt);
    return hash === customer.passwordHash ? crypto.randomUUID() : null;
  }
}
