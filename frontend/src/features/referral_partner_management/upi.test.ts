import { expect, it } from "vitest";
import { validUpi } from "./upi";

it.each(["9876543210@ybl","9876543210@ibl","9876543210@axl","9876543210@paytm","9876543210@oksbi","viki@okhdfcbank","rahul.sharma@okaxis","user@upi"," A.Name_1-test@NewProvider "])("accepts structural UPI %s",value=>expect(validUpi(value)).toBe(true));
it.each(["","@upi","name@","name","name@@upi","n ame@upi","name@u pi","*%$@upi","a".repeat(256)+"@upi"])("rejects malformed UPI %s",value=>expect(validUpi(value)).toBe(false));
