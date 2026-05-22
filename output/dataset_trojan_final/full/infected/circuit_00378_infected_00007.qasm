OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
gate mcx q0,q1,q2,q3 { h q3; p(pi/8) q0; p(pi/8) q1; p(pi/8) q2; p(pi/8) q3; cx q0,q1; p(-pi/8) q1; cx q0,q1; cx q1,q2; p(-pi/8) q2; cx q0,q2; p(pi/8) q2; cx q1,q2; p(-pi/8) q2; cx q0,q2; cx q2,q3; p(-pi/8) q3; cx q1,q3; p(pi/8) q3; cx q2,q3; p(-pi/8) q3; cx q0,q3; p(pi/8) q3; cx q2,q3; p(-pi/8) q3; cx q1,q3; p(pi/8) q3; cx q2,q3; p(-pi/8) q3; cx q0,q3; h q3; }
qreg q[16];
mcphase(pi/4) q[6],q[7];
ccx q[13],q[14],q[15];
mcx q[15],q[14],q[13],q[12];
ccx q[12],q[10],q[11];
mcx q[11],q[10],q[12],q[9];
ccx q[9],q[7],q[8];
mcx q[8],q[7],q[9],q[6];
ccx q[6],q[4],q[5];
mcx q[5],q[4],q[6],q[3];
ccx q[3],q[1],q[2];
mcx q[2],q[1],q[3],q[0];
ccx q[2],q[3],q[1];
cx q[3],q[2];
ccx q[5],q[6],q[4];
cx q[6],q[5];
ccx q[8],q[9],q[7];
cx q[9],q[8];
ccx q[11],q[12],q[10];
cx q[12],q[11];
ccx q[15],q[13],q[14];
cx q[13],q[15];
