// Contract fixed by croc_domain.sv and riscv-dbg/dm_pkg.sv for this one-hart design.
`timescale 1ns/1ps
module hartinfo_tb;
  croc_chip dut ();
  localparam logic [31:0] EXPECTED = {8'd0, 4'd2, 3'd0, 1'b1, 4'd2, 12'h380};
`ifdef RTL
  wire [31:0] observed = dut.i_croc_soc.i_croc.i_dm_top.hartinfo_i;
`else
  // DC writes the packed struct as 32 escaped identifiers, MSB first.
  wire [31:0] observed = {
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[31] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[30] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[29] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[28] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[27] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[26] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[25] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero1[24] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].nscratch[23] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].nscratch[22] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].nscratch[21] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].nscratch[20] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero0[19] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero0[18] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].zero0[17] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaccess ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].datasize[15] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].datasize[14] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].datasize[13] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].datasize[12] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[11] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[10] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[9] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[8] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[7] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[6] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[5] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[4] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[3] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[2] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[1] ,
    dut.i_croc_soc.i_croc.i_dm_top.\hartinfo_i[0].dataaddr[0]
  };
`endif
  initial begin
    #10;
    $display("HARTINFO actual=%08h expected=%08h", observed, EXPECTED);
    if (observed !== EXPECTED) $display("HARTINFO_FAIL");
    else $display("HARTINFO_PASS");
    $finish;
  end
endmodule
