import { Pool } from 'pg';

export class Database {
  private pool = new Pool({ connectionString: process.env.DATABASE_URL });

  async execute(sql: string, params: unknown[]) {
    const client = await this.pool.connect();
    try {
      return await client.query(sql, params);
    } finally {
      client.release();
    }
  }
}
