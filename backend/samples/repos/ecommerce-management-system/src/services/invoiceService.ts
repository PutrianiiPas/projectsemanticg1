import { OrderRecord } from '../types/order';
import { PdfRenderer } from '../utils/pdfRenderer';
import { PrinterQueue } from '../config/printer';

/**
 * Generates invoices for shipped orders.
 */
export class InvoiceService {
  constructor(private pdf: PdfRenderer, private printer: PrinterQueue) {}

  public async generateInvoicePdf(order: OrderRecord): Promise<Buffer> {
    return this.pdf.render('invoice', {
      orderId: order.id,
      lines: order.items,
      total: order.totalAmount,
    });
  }

  // Print a paper invoice in the warehouse to put inside the parcel.
  public async printPaperInvoice(order: OrderRecord): Promise<void> {
    const document = await this.generateInvoicePdf(order);
    await this.printer.enqueue('warehouse-printer-1', document);
  }
}
