import { jsPDF } from "jspdf";
import "svg2pdf.js";
import { zipSync, strToU8 } from "fflate";
window.MetirWriters = { jsPDF, zipSync, strToU8 };
