-- Held-out evaluation database: a group of clinics that share tables, split by clinic_code.
CREATE TABLE doctors (
  id INT PRIMARY KEY, clinic_code TEXT NOT NULL, full_name TEXT NOT NULL, specialty TEXT NOT NULL,
  joined_on DATE NOT NULL, consultation_fee NUMERIC(10,2) NOT NULL);
CREATE TABLE patients (
  id INT PRIMARY KEY, clinic_code TEXT NOT NULL, full_name TEXT NOT NULL, phone TEXT NOT NULL, gender TEXT NOT NULL,
  birth_date DATE NOT NULL, city TEXT NOT NULL, insurance_provider TEXT);
CREATE TABLE appointments (
  id INT PRIMARY KEY, clinic_code TEXT NOT NULL, patient_id INT NOT NULL REFERENCES patients(id),
  doctor_id INT NOT NULL REFERENCES doctors(id), starts_at TIMESTAMP NOT NULL, duration_minutes INT NOT NULL,
  visit_type TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE payments (
  id INT PRIMARY KEY, clinic_code TEXT NOT NULL, appointment_id INT NOT NULL REFERENCES appointments(id),
  amount NUMERIC(10,2) NOT NULL, method TEXT NOT NULL, paid_on DATE NOT NULL);
CREATE TABLE medicines (id INT PRIMARY KEY, name TEXT NOT NULL, form TEXT NOT NULL, unit_price NUMERIC(10,2) NOT NULL);
CREATE TABLE prescriptions (
  id INT PRIMARY KEY, clinic_code TEXT NOT NULL, appointment_id INT NOT NULL REFERENCES appointments(id),
  medicine_id INT NOT NULL REFERENCES medicines(id), quantity INT NOT NULL, days INT NOT NULL);
