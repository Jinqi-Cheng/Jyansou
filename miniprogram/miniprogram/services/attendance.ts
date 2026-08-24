import type { AttendanceResponse } from "../types/api"
import { request } from "../utils/request"


export function getAttendance(): Promise<AttendanceResponse> {
  return request<AttendanceResponse>("/attendance/")
}

export function checkIn(qrCode: string): Promise<AttendanceResponse> {
  return request<AttendanceResponse>("/attendance/check-in/", {
    method: "POST",
    data: { qr_code: qrCode },
  })
}

export function checkOut(qrCode: string): Promise<AttendanceResponse> {
  return request<AttendanceResponse>("/attendance/check-out/", {
    method: "POST",
    data: { qr_code: qrCode },
  })
}
