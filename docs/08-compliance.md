# 8. Compliance Requirements (India)

> This is an engineering checklist, not legal advice. Regulations below change frequently (several were amended in 2023–2025). Every item must be confirmed with a qualified Indian regulatory/legal advisor before launch. Items marked **[verify]** are ones where the exact current rule, threshold or rate must be checked.

## 8.1 Medical devices — Medical Devices Rules, 2017 (CDSCO)

| Requirement | System impact |
|---|---|
| Contact lenses and lens care solutions are regulated medical devices; licensing for all risk classes has been mandatory since 2022–23. Classification of each product **[verify]** | Product fields: `device_license_no`, manufacturer/importer details; publish blocked without them |
| Sale/stocking/distribution registration for medical device sellers (State Licensing Authority) **[verify current form and applicability to online sellers]** | Seller licence in Settings, displayed in footer/legal page |
| Buy only from licensed importers/distributors | Supplier `medical_device_license_no` + `license_valid_till`; POs blocked on expiry; expiry alerts |
| Batch traceability and recall capability | Stock Batch per lot; Sales Order ↔ batch via Stock Movement; "customers who received batch X" report |
| Do not sell expired / short-dated stock | FEFO + `min_shelf_life_days`; expiry job; supplier dispatch validation |
| Adverse event / complaint handling (Materiovigilance Programme of India) | Complaint category on Contact Enquiry/Return; export for reporting |

## 8.2 Prescription & clinical

| Requirement | System impact |
|---|---|
| India has no single statute equivalent to the US "contact lens Rx verification" law, but clinical good practice and platform liability favour prescription-based supply, especially toric/multifocal/coloured **[verify with counsel; decide policy]** | `rx_required_mode` setting; verification workflow |
| Reviewers should be registered optometrists/ophthalmologists (NCAHP Act 2021 for allied health professionals; NMC for ophthalmologists) **[verify registration status timelines]** | Optometrist users store registration no.; verification records verifier |
| Rx is health data | Private files, restricted role, access audit, retention policy |
| No medical claims in marketing | Content review; ASCI guidelines |

## 8.3 Data protection — DPDP Act 2023 & DPDP Rules 2025

The Rules were notified in Nov 2025 with phased commencement (most obligations ~18 months later) **[verify effective dates]**. Build for full compliance from day one.

| Requirement | System impact |
|---|---|
| Notice + free, specific, informed consent; itemised purposes; withdrawal as easy as giving | Consent record (version + timestamp) on Customer Profile; separate marketing consent; privacy notice versioning |
| Children (< 18): verifiable parental consent | DOB at registration, block < `min_customer_age` (simplest) |
| Data principal rights: access, correction, erasure, grievance, nomination | `export_my_data`, `request_erasure`, profile edit, grievance contact |
| Reasonable security safeguards (encryption, access control, logs, backups) | See 07 §7.6 |
| Breach notification to Data Protection Board and affected users | Incident runbook; contact templates |
| Retention limits; erase when purpose served (subject to legal retention) | Retention jobs; anonymisation service |
| Processor contracts (suppliers receiving drop-ship addresses, couriers, SMS/email, hosting) | Data minimisation in PO view; DPAs with vendors |
| Cross-border transfer restrictions (negative list) | Host in India (AWS ap-south-1 / Indian DC) |

## 8.4 Consumer protection — CPA 2019, Consumer Protection (E-Commerce) Rules 2020, Dark Patterns Guidelines 2023

| Requirement | System impact |
|---|---|
| Display legal name, address, contact, GSTIN of seller; grievance officer (acknowledge within 48 h, resolve within 1 month) | Settings → footer, Contact, order emails |
| Total price including all taxes and charges shown before purchase; no drip pricing | Checkout summary shows MRP, discount, GST, shipping, COD fee upfront |
| Return, refund, exchange, warranty, delivery, cancellation policies displayed | Policy pages; return window from Settings |
| Country of origin, expiry details shown | Product page fields; expiry/shelf-life note |
| No fake reviews; review authenticity (IS 19000:2022 voluntary standard) | Verified-purchase reviews, moderation, no incentivised reviews without disclosure |
| No dark patterns (false urgency, basket sneaking, forced action, confirm-shaming, subscription traps) | UX review checklist; no pre-ticked add-ons; no fake "only 2 left" |
| Cancellation charges not higher than those borne by seller | Cancellation policy |

## 8.5 Legal Metrology (Packaged Commodities) Rules, 2011 (e-commerce declarations)

Display on product page: manufacturer/packer/importer name & address, generic name, net quantity (lenses per pack / ml), MRP inclusive of taxes, month/year of manufacture or best-before guidance, country of origin, consumer care details. → Product fields + template.

## 8.6 Tax — GST

| Requirement | System impact |
|---|---|
| GST registration; tax invoice per order with HSN, GSTIN, place of supply | Invoice print format; `hsn_code`, `gst_rate` on product |
| Intra-state CGST+SGST vs inter-state IGST | `tax.py` using seller state vs shipping state |
| Rate for contact lenses / solutions changed in 2025 GST rationalisation **[verify current rates per HSN]** | Rates configurable per product, never hard-coded |
| E-invoicing (IRN) above turnover threshold; e-way bill for consignments above threshold **[verify thresholds]** | Integration hook point in invoice service (future) |
| TCS (s.52) applies if operating as a marketplace for third-party sellers | Depends on business model decision |
| Record retention 72 months | Retention policy (04 §4.5) |

## 8.7 IT Act 2000 & CERT-In Directions (April 2022)

| Requirement | System impact |
|---|---|
| Maintain ICT system logs for 180 days within India | Audit Log + Nginx/Frappe logs retained, archived to S3 Mumbai |
| Report cyber incidents to CERT-In within 6 hours | Incident runbook, on-call contact |
| Sync clocks with NTP (NIC/NPL) | Server chrony config |
| Intermediary Guidelines 2021 (if marketplace) | Grievance mechanism, terms |

## 8.8 Payments (when gateway added)

- Use an RBI-authorised Payment Aggregator (Razorpay/Cashfree are). Never store card data; no PCI scope beyond SAQ-A with hosted checkout.
- Verify webhook signatures; refunds to original method; follow RBI TAT for failed-transaction reversals.
- COD: cash handling reconciliation via Payment Record `collected_by`.

## 8.9 Communications

- SMS: TRAI TCCCPR 2018 — DLT registration of entity, sender ID (header) and every template; transactional vs promotional separation.
- WhatsApp Business: opt-in required; template approval.
- Email: unsubscribe for marketing; marketing only with consent flag.

## 8.10 Commercial / IP

- Authorised reseller agreements with brands/distributors (trademark use, grey-import risk).
- Shops & Establishments registration for warehouse/office.
- Accessibility: target WCAG 2.1 AA (RPwD Act 2016 alignment).
- Terms of use, privacy policy, cookie notice, shipping/returns policy, Rx policy — drafted by counsel.

## 8.11 Pre-launch compliance gate

- [ ] Product licences & labels data complete for every published SKU
- [ ] Seller/supplier licences verified and stored
- [ ] Rx policy decided and implemented
- [ ] Privacy notice + consent flows reviewed by counsel; DPAs signed
- [ ] Grievance officer appointed and displayed
- [ ] GST rates/HSN confirmed; invoice format reviewed by CA
- [ ] Logs retained 180 days; incident runbook tested
- [ ] DLT registration done (if SMS)
- [ ] Penetration test / security review done
